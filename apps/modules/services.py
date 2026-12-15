"""
==============================================================================
Módulo: Serviços de Inteligência & Sincronização de Módulos (Modules Services)
Caminho: apps/modules/services.py
==============================================================================

Normaliza metadados técnicos enviados pelo CI/CD (`tech_stack`,
`dependencies_health`, `depends_on`) e executa sincronização sob demanda com
a API oficial do GitHub (`repos/<owner>/<repo>` e `/releases/latest`).
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone
from releases.models import Release, parse_semver

from modules.models import Module

GITHUB_API_BASE = "https://api.github.com"
GITHUB_API_TIMEOUT_SECONDS = 8
HTTP_OK = 200
GITHUB_REPO_PARTS = 2


def parse_json_payload(raw_value: Any, expected_type: type) -> tuple[Any, str | None]:
    """Faz parse seguro de campo JSON enviado como string (multipart) ou já desserializado."""
    if raw_value is None or raw_value == "":
        return None, None
    if isinstance(raw_value, expected_type):
        return raw_value, None
    if isinstance(raw_value, str):
        try:
            parsed = json.loads(raw_value)
        except ValueError:
            return None, "JSON inválido."
        if isinstance(parsed, expected_type):
            return parsed, None
    return None, f"Tipo inválido: esperado {expected_type.__name__}."


def normalize_tech_stack(raw_stack: dict[str, Any]) -> dict[str, str]:
    """Normaliza chaves e valores textuais de `tech_stack`."""
    normalized: dict[str, str] = {}
    for key, val in raw_stack.items():
        clean_key = str(key or "").strip()[:60]
        if not clean_key:
            continue
        if isinstance(val, list):
            normalized[clean_key] = ", ".join(str(item).strip() for item in val if str(item).strip())
        elif val is not None:
            normalized[clean_key] = str(val).strip()[:255]
    return normalized


def normalize_dependencies_health(raw_items: list[Any]) -> list[dict[str, Any]]:
    """Normaliza lista de auditoria de bibliotecas para o formato padrão."""
    cleaned: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:120]
        if not name:
            continue
        current = str(item.get("current") or "").strip()[:60]
        latest = str(item.get("latest") or current).strip()[:60]
        outdated = bool(item.get("outdated"))
        if not outdated and current and latest and current != latest:
            outdated = True
        cleaned.append(
            {
                "name": name,
                "current": current,
                "latest": latest,
                "outdated": outdated,
            }
        )
    return cleaned


def _resolve_depends_on_modules(
    module: Module,
    depends_on_slugs: list[str],
) -> tuple[list[Module] | None, str | None]:
    clean_slugs = [str(slug).strip().lower() for slug in depends_on_slugs if str(slug).strip()]
    if module.slug in clean_slugs:
        return None, "Um módulo não pode depender de si mesmo."

    resolved_deps = list(
        Module.objects.filter(slug__in=clean_slugs, idle=False).select_related("platform")
    )
    found_slugs = {dep.slug for dep in resolved_deps}
    missing = [slug for slug in clean_slugs if slug not in found_slugs]
    if missing:
        return None, f"Dependências não encontradas ou inativas: {', '.join(missing)}."

    for dep in resolved_deps:
        if dep.platform_id != module.platform_id:
            return None, f"A dependência '{dep.slug}' pertence a outra plataforma."

    return resolved_deps, None


def apply_module_metadata(
    module: Module,
    *,
    repository_url: str | None = None,
    tech_stack: dict[str, Any] | None = None,
    dependencies_health: list[Any] | None = None,
    depends_on_slugs: list[str] | None = None,
) -> tuple[bool, str | None]:
    """
    Aplica atualizações de metadados técnicos ao `Module` e grava `metadata_synced_at`.
    Retorna `(changed, error_message)`.
    """
    update_fields: list[str] = []

    if repository_url is not None and repository_url.strip():
        module.repository_url = repository_url.strip()[:255]
        update_fields.append("repository_url")

    if tech_stack is not None:
        module.tech_stack = normalize_tech_stack(tech_stack)
        update_fields.append("tech_stack")

    if dependencies_health is not None:
        module.dependencies_health = normalize_dependencies_health(dependencies_health)
        update_fields.append("dependencies_health")

    resolved_deps: list[Module] | None = None
    if depends_on_slugs is not None:
        resolved_deps, dep_err = _resolve_depends_on_modules(module, depends_on_slugs)
        if dep_err:
            return False, dep_err

    if update_fields or resolved_deps is not None:
        module.metadata_synced_at = timezone.now()
        update_fields.append("metadata_synced_at")
        module.save(update_fields=update_fields)
        if resolved_deps is not None:
            module.depends_on.set(resolved_deps)
        return True, None

    return False, None


def extract_github_owner_repo(repository_url: str) -> tuple[str, str] | None:
    """Extrai `(owner, repo)` de uma URL GitHub (ex.: https://github.com/vettryx/vettryx-hub)."""
    raw = (repository_url or "").strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        return None
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) < GITHUB_REPO_PARTS:
        return None
    owner = parts[0]
    repo = re.sub(r"\.git$", "", parts[1], flags=re.IGNORECASE)
    if not owner or not repo:
        return None
    return owner, repo


def _build_github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "VETTRYX-Hub/0.17.0",
    }
    token = getattr(settings, "GITHUB_TOKEN", "") or ""
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _infer_channel_from_version(version: str, prerelease: bool = False) -> str:
    lower = version.lower()
    if "-beta" in lower:
        return Release.Channel.BETA
    if "-rc" in lower or prerelease:
        return Release.Channel.RC
    return Release.Channel.STABLE


def _fetch_github_json(url: str, headers: dict[str, str]) -> tuple[int | None, dict | None]:
    try:
        resp = requests.get(url, headers=headers, timeout=GITHUB_API_TIMEOUT_SECONDS)
        if resp.status_code != HTTP_OK:
            return resp.status_code, None
        data = resp.json()
        return (HTTP_OK, data) if isinstance(data, dict) else (HTTP_OK, None)
    except (requests.RequestException, ValueError):
        return None, None


def _select_github_release_download(
    rel_data: dict[str, Any],
    module_slug: str,
    version: str,
) -> tuple[str, str]:
    for asset in rel_data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        asset_name = str(asset.get("name") or "")
        if asset_name.lower().endswith((".zip", ".tar.gz", ".tgz")):
            return str(asset.get("browser_download_url") or ""), asset_name
    return str(rel_data.get("zipball_url") or ""), f"{module_slug}-{version}.zip"


def _sync_latest_github_release(
    module: Module,
    owner: str,
    repo: str,
    headers: dict[str, str],
) -> tuple[Release | None, bool]:
    """Importa a última release publicada do GitHub caso ainda não exista na Hub."""
    _, rel_data = _fetch_github_json(
        f"{GITHUB_API_BASE}/repos/{owner}/{repo}/releases/latest",
        headers,
    )
    if not rel_data:
        return None, False

    version = str(rel_data.get("tag_name") or "").strip().lstrip("vV")
    try:
        if not version:
            return None, False
        parse_semver(version)
    except ValueError:
        return None, False

    existing = Release.objects.filter(module=module, version=version).first()
    if existing is not None:
        return existing, False

    download_url, filename = _select_github_release_download(rel_data, module.slug, version)
    package_bytes = b""
    if download_url:
        try:
            pkg_resp = requests.get(download_url, headers=headers, timeout=GITHUB_API_TIMEOUT_SECONDS)
            if pkg_resp.status_code == HTTP_OK:
                package_bytes = pkg_resp.content
        except requests.RequestException:
            package_bytes = b""

    if not package_bytes:
        return None, False

    release = Release(
        module=module,
        version=version,
        channel=_infer_channel_from_version(version, bool(rel_data.get("prerelease"))),
        changelog=str(rel_data.get("body") or "").strip(),
        is_published=not bool(rel_data.get("draft")),
        idle=False,
    )
    release.package_file.save(filename, ContentFile(package_bytes), save=False)
    release.save()
    return release, True


def _apply_github_repo_fields(module: Module, repo_data: dict[str, Any], fallback_url: str) -> None:
    update_fields = ["metadata_synced_at"]
    html_url = str(repo_data.get("html_url") or fallback_url).strip()[:255]
    if html_url and html_url != module.repository_url:
        module.repository_url = html_url
        update_fields.append("repository_url")

    description = str(repo_data.get("description") or "").strip()
    if description and not (module.notes or "").strip():
        module.notes = description
        update_fields.append("notes")

    language = str(repo_data.get("language") or "").strip()
    stack = dict(module.tech_stack) if isinstance(module.tech_stack, dict) else {}
    if language and not stack.get("language"):
        stack["language"] = language
    if description:
        stack["summary"] = description[:255]
    if stack != module.tech_stack:
        module.tech_stack = stack
        update_fields.append("tech_stack")

    module.metadata_synced_at = timezone.now()
    module.save(update_fields=update_fields)


def sync_module_from_github(module: Module) -> dict[str, Any]:
    """
    Sincroniza metadados do repositório GitHub e importa a última release publicada
    caso ainda não exista na VETTRYX Hub.
    """
    target_url = (module.repository_url or "").strip() or (
        f"https://github.com/vettryx/{module.slug}" if module.slug else ""
    )
    owner_repo = extract_github_owner_repo(target_url)
    if owner_repo is None:
        return {
            "ok": False,
            "message": "Informe uma URL válida do GitHub (ex.: https://github.com/vettryx/repo) antes de sincronizar.",
            "release_imported": False,
        }

    owner, repo = owner_repo
    headers = _build_github_headers()
    status_code, repo_data = _fetch_github_json(f"{GITHUB_API_BASE}/repos/{owner}/{repo}", headers)
    if status_code is None:
        return {
            "ok": False,
            "message": "Falha de conexão com a API do GitHub. Tente novamente em instantes.",
            "release_imported": False,
        }
    if status_code != HTTP_OK or not repo_data:
        return {
            "ok": False,
            "message": (
                f"GitHub retornou HTTP {status_code} ao consultar {owner}/{repo}. "
                "Verifique a URL ou configure GITHUB_TOKEN para repositórios privados."
            ),
            "release_imported": False,
        }

    _apply_github_repo_fields(module, repo_data, target_url)
    release, imported = _sync_latest_github_release(module, owner, repo, headers)
    if imported and release is not None:
        msg = f"Sincronizado com GitHub ({owner}/{repo}) e release v{release.version} importada!"
    elif release is not None:
        msg = f"Sincronizado com GitHub ({owner}/{repo}). Release v{release.version} já estava atualizada."
    else:
        msg = f"Metadados sincronizados com GitHub ({owner}/{repo})."

    return {
        "ok": True,
        "message": msg,
        "release_imported": imported,
        "release_version": release.version if release else None,
    }
