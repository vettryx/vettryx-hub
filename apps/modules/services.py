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
from datetime import UTC
from typing import Any
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from releases.models import Release, parse_semver

from modules.models import Module

GITHUB_API_BASE = "https://api.github.com"
GITHUB_API_TIMEOUT_SECONDS = 8
GITHUB_RELEASES_PER_PAGE = 100
GITHUB_MAX_RELEASE_PAGES = 50
HTTP_OK = 200
GITHUB_REPO_PARTS = 2
_LINK_NEXT_RE = re.compile(r'<([^>]+)>;\s*rel="next"')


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
        "User-Agent": "VETTRYX-Hub/1.0.1",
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


def _extract_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    match = _LINK_NEXT_RE.search(link_header)
    return match.group(1) if match else None


def _parse_github_datetime(raw_value: Any):
    if not raw_value:
        return None
    parsed = parse_datetime(str(raw_value).strip())
    if parsed is None:
        return None
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, UTC)
    return parsed


def _fetch_github_json(url: str, headers: dict[str, str]) -> tuple[int | None, dict | None]:
    try:
        resp = requests.get(url, headers=headers, timeout=GITHUB_API_TIMEOUT_SECONDS)
        if resp.status_code != HTTP_OK:
            return resp.status_code, None
        data = resp.json()
        return (HTTP_OK, data) if isinstance(data, dict) else (HTTP_OK, None)
    except (requests.RequestException, ValueError):
        return None, None


def _fetch_all_github_releases(
    owner: str,
    repo: str,
    headers: dict[str, str],
    max_pages: int = GITHUB_MAX_RELEASE_PAGES,
) -> list[dict[str, Any]]:
    """Pagina todas as releases do repositório via GitHub API seguindo `Link: rel=\"next\"`."""
    all_releases: list[dict[str, Any]] = []
    next_url: str | None = (
        f"{GITHUB_API_BASE}/repos/{owner}/{repo}/releases?per_page={GITHUB_RELEASES_PER_PAGE}"
    )

    for _ in range(max_pages):
        if not next_url:
            break
        try:
            resp = requests.get(next_url, headers=headers, timeout=GITHUB_API_TIMEOUT_SECONDS)
        except requests.RequestException:
            break
        if resp.status_code != HTTP_OK:
            break
        try:
            page_data = resp.json()
        except ValueError:
            break
        if not isinstance(page_data, list):
            break

        all_releases.extend(item for item in page_data if isinstance(item, dict))
        resp_headers = getattr(resp, "headers", None)
        link_header = resp_headers.get("Link") if hasattr(resp_headers, "get") else None
        next_url = _extract_next_link(link_header)

    return all_releases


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


def _download_github_release_bytes(download_url: str, headers: dict[str, str]) -> bytes:
    if not download_url:
        return b""
    try:
        pkg_resp = requests.get(download_url, headers=headers, timeout=GITHUB_API_TIMEOUT_SECONDS)
        if pkg_resp.status_code == HTTP_OK:
            return pkg_resp.content
    except requests.RequestException:
        return b""
    return b""


def _update_existing_github_release(
    existing: Release,
    *,
    channel: str,
    changelog: str,
    published_at: Any,
) -> bool:
    update_fields: list[str] = []
    if existing.changelog != changelog:
        existing.changelog = changelog
        update_fields.append("changelog")
    if existing.channel != channel:
        existing.channel = channel
        update_fields.append("channel")
    if not existing.is_published:
        existing.is_published = True
        update_fields.append("is_published")
    if published_at is not None and existing.published_at != published_at:
        existing.published_at = published_at
        update_fields.append("published_at")
    if not update_fields:
        return False
    existing.save(update_fields=update_fields)
    return True


def _sync_single_github_release(
    module: Module,
    rel_data: dict[str, Any],
    headers: dict[str, str],
) -> tuple[str | None, str]:
    """Processa uma única release do GitHub; retorna `(version, 'imported' | 'updated' | 'unchanged' | 'skipped')`."""
    if bool(rel_data.get("draft")):
        return None, "skipped"

    version = str(rel_data.get("tag_name") or "").strip().lstrip("vV")
    if not version:
        return None, "skipped"
    try:
        parse_semver(version)
    except ValueError:
        return None, "skipped"

    channel = _infer_channel_from_version(version, bool(rel_data.get("prerelease")))
    changelog = str(rel_data.get("body") or "").strip()
    published_at = _parse_github_datetime(
        rel_data.get("published_at") or rel_data.get("created_at")
    )

    existing = Release.objects.filter(module=module, version=version).first()
    if existing is not None:
        changed = _update_existing_github_release(
            existing,
            channel=channel,
            changelog=changelog,
            published_at=published_at,
        )
        return version, ("updated" if changed else "unchanged")

    download_url, filename = _select_github_release_download(rel_data, module.slug, version)
    package_bytes = _download_github_release_bytes(download_url, headers)
    if not package_bytes:
        return None, "skipped"

    release = Release(
        module=module,
        version=version,
        channel=channel,
        changelog=changelog,
        is_published=True,
        published_at=published_at,
        idle=False,
    )
    release.package_file.save(filename, ContentFile(package_bytes), save=False)
    release.save()
    return version, "imported"


def _sync_github_releases(
    module: Module,
    owner: str,
    repo: str,
    headers: dict[str, str],
) -> dict[str, Any]:
    """Importa e atualiza de forma idempotente todas as releases publicadas do GitHub."""
    raw_releases = _fetch_all_github_releases(owner, repo, headers)
    imported_count = 0
    updated_count = 0
    latest_version: str | None = None
    latest_semver = None

    for rel_data in raw_releases:
        version, outcome = _sync_single_github_release(module, rel_data, headers)
        if version is None:
            continue
        if outcome == "imported":
            imported_count += 1
        elif outcome == "updated":
            updated_count += 1

        parsed_ver = parse_semver(version)
        if latest_semver is None or parsed_ver > latest_semver:
            latest_semver = parsed_ver
            latest_version = version

    return {
        "imported": imported_count,
        "updated": updated_count,
        "total": imported_count + updated_count,
        "latest_version": latest_version,
    }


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


def _format_github_sync_message(owner: str, repo: str, summary: dict[str, Any]) -> str:
    imported = summary["imported"]
    updated = summary["updated"]
    latest_version = summary["latest_version"]
    if imported and updated:
        return (
            f"Sincronizado com GitHub ({owner}/{repo}): "
            f"{imported} release(s) importada(s) e {updated} atualizada(s)."
        )
    if imported:
        if imported == 1 and latest_version:
            return f"Sincronizado com GitHub ({owner}/{repo}) e release v{latest_version} importada!"
        return f"Sincronizado com GitHub ({owner}/{repo}): {imported} release(s) importada(s)."
    if updated:
        return f"Sincronizado com GitHub ({owner}/{repo}): {updated} release(s) atualizada(s)."
    if latest_version:
        return f"Sincronizado com GitHub ({owner}/{repo}). Releases já estavam atualizadas (v{latest_version})."
    return f"Metadados sincronizados com GitHub ({owner}/{repo})."


def sync_module_from_github(module: Module) -> dict[str, Any]:
    """
    Sincroniza metadados do repositório GitHub e importa/atualiza todas as releases
    publicadas na VETTRYX Hub de forma paginada e idempotente.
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
            "releases_imported": 0,
            "releases_updated": 0,
        }

    owner, repo = owner_repo
    headers = _build_github_headers()
    status_code, repo_data = _fetch_github_json(f"{GITHUB_API_BASE}/repos/{owner}/{repo}", headers)
    if status_code is None:
        return {
            "ok": False,
            "message": "Falha de conexão com a API do GitHub. Tente novamente em instantes.",
            "release_imported": False,
            "releases_imported": 0,
            "releases_updated": 0,
        }
    if status_code != HTTP_OK or not repo_data:
        return {
            "ok": False,
            "message": (
                f"GitHub retornou HTTP {status_code} ao consultar {owner}/{repo}. "
                "Verifique a URL ou configure GITHUB_TOKEN para repositórios privados."
            ),
            "release_imported": False,
            "releases_imported": 0,
            "releases_updated": 0,
        }

    _apply_github_repo_fields(module, repo_data, target_url)
    summary = _sync_github_releases(module, owner, repo, headers)
    imported = summary["imported"]
    updated = summary["updated"]
    latest_version = summary["latest_version"]

    return {
        "ok": True,
        "message": _format_github_sync_message(owner, repo, summary),
        "release_imported": imported > 0,
        "releases_imported": imported,
        "releases_updated": updated,
        "release_version": latest_version,
    }
