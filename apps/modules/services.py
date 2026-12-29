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
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from datetime import UTC
from time import monotonic
from typing import Any, TypedDict, Unpack
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from releases.models import Release, parse_semver

from modules.models import Module, ModuleAuditEvent

logger = logging.getLogger(__name__)

GITHUB_API_BASE = "https://api.github.com"
GITHUB_TIMEOUT = (5, 10)
GITHUB_SYNC_SECONDS = 20
_github_deadline: ContextVar[float | None] = ContextVar("github_deadline", default=None)
_github_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="github")
GITHUB_RELEASES_PER_PAGE = 100
GITHUB_MAX_RELEASE_PAGES = 50
HTTP_OK = 200
GITHUB_REPO_PARTS = 2
_LINK_NEXT_RE = re.compile(r'<([^>]+)>;\s*rel="next"')


def record_module_event(
    module: Module,
    event_type: str,
    title: str,
    details: str = "",
    actor: str = "Sistema",
) -> ModuleAuditEvent:
    """Registra um evento cronológico imutável na trilha de auditoria do Módulo."""
    return ModuleAuditEvent.objects.create(
        module=module,
        event_type=event_type,
        title=title[:255],
        details=details,
        actor=(actor or "Sistema")[:150],
    )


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


def _detect_dependency_ids(module: Module) -> set[int]:
    """Identifica pacotes da auditoria que são módulos ativos da mesma plataforma."""
    slugs = {
        item["name"].strip().lower().replace("_", "-") for item in module.dependencies_health
    }
    return set(
        Module.objects.filter(platform_id=module.platform_id, idle=False, slug__in=slugs)
        .exclude(pk=module.pk)
        .values_list("pk", flat=True)
    )


class ModuleMetadata(TypedDict, total=False):
    declared_version: str | None
    repository_url: str | None
    tech_stack: dict[str, Any] | None
    dependencies_health: list[Any] | None
    depends_on_slugs: list[str] | None


def _clean_declared_version(module: Module, value: str) -> str:
    if not isinstance(value, str):
        raise ValidationError("Informe uma versão SemVer em formato de texto.")
    return Module._meta.get_field("declared_version").clean(value.strip(), module)


def apply_module_metadata(
    module: Module,
    **metadata: Unpack[ModuleMetadata],
) -> tuple[bool, str | None]:
    """
    Aplica atualizações de metadados técnicos ao `Module` e grava `metadata_synced_at`.
    Retorna `(changed, error_message)`.
    """
    update_fields: list[str] = []

    repository_url = metadata.get("repository_url")
    tech_stack = metadata.get("tech_stack")
    dependencies_health = metadata.get("dependencies_health")
    depends_on_slugs = metadata.get("depends_on_slugs")

    if (declared_version := metadata.get("declared_version")) is not None:
        try:
            module.declared_version = _clean_declared_version(module, declared_version)
        except ValidationError as exc:
            return False, f"Campo 'declared_version' inválido: {exc.messages[0]}"
        update_fields.append("declared_version")

    if repository_url is not None and repository_url.strip():
        module.repository_url = repository_url.strip()[:255]
        update_fields.append("repository_url")

    if tech_stack is not None:
        module.tech_stack = normalize_tech_stack(tech_stack)
        update_fields.append("tech_stack")

    dependency_ids: set[int] = set()
    if dependencies_health is not None:
        module.dependencies_health = normalize_dependencies_health(dependencies_health)
        dependency_ids = _detect_dependency_ids(module)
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
        dependency_ids.update(dep.pk for dep in resolved_deps or [])
        if dependency_ids:
            module.depends_on.add(*dependency_ids)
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


INTERNAL_REPOS = {"clients", "services", "materials", "rooms", "orders"}


def github_repository_url(module: Module) -> str:
    url = (module.repository_url or "").strip()
    if not url and module.slug:
        slug = "vettryx-solutions" if module.slug == "vettryx-os-core" else module.slug
        return f"https://github.com/vettryx/{slug}"
    return url


def inherits_github_repository(module: Module) -> bool:
    if not module.parent_core_id:
        return False
    own = extract_github_owner_repo((module.repository_url or "").lower())
    if not own or (own[0] == "vettryx" and own[1] in INTERNAL_REPOS):
        return True
    return own == extract_github_owner_repo(github_repository_url(module.parent_core).lower())


_NUMBER = r"(?:0|[1-9][0-9]*)"
_PRE = rf"(?:{_NUMBER}|[0-9]*[a-zA-Z-][a-zA-Z0-9-]*)"
_SEMVER = re.compile(
    rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER})"
    rf"(?:-{_PRE}(?:\.{_PRE})*)?(?:\+[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*)?"
)


def dependency_risk(current, latest):
    """Classifica avanços pelo primeiro componente numérico diferente."""
    old = _SEMVER.fullmatch(current) if isinstance(current, str) else None
    new = _SEMVER.fullmatch(latest) if isinstance(latest, str) else None
    if old and new:
        for before, after, level in zip(
            old.groups(), new.groups(), ("high", "medium", "low"), strict=True
        ):
            if before != after:
                return level if (len(after), after) > (len(before), before) else "unknown"
    return "unknown"


def audited_dependencies(module):
    rows = module.dependencies_health
    if not isinstance(rows, list):
        return []
    return [
        {**row, "risk_level": dependency_risk(row.get("current"), row.get("latest"))}
        for row in rows
        if isinstance(row, dict)
    ]


def update_repository(module):
    if not module.outdated_libraries_count:
        return None
    repo = extract_github_owner_repo(module.repository_url)
    if (
        repo
        and re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+", "/".join(repo))
        and repo[1] not in {".", ".."}
    ):
        return "/".join(repo)
    return None


def request_safe_update(module, actor):
    repo = update_repository(module)
    if not repo:
        return False, "É necessário um repositório GitHub e bibliotecas desatualizadas."
    headers = _build_github_headers()
    if "Authorization" not in headers:
        ok, message = True, "Intenção registrada. CI não acionada por falta de GITHUB_TOKEN."
    else:
        try:
            response = requests.post(
                f"https://api.github.com/repos/{repo}/actions/workflows/safe-update.yml/dispatches",
                headers=headers,
                json={"ref": "main"},
                timeout=GITHUB_TIMEOUT,
                allow_redirects=False,
            )
            ok = response.status_code in {200, 204}
        except requests.RequestException:
            ok = False
        message = (
            "Solicitação aceita pelo GitHub. Acompanhe a validação no Actions."
            if ok
            else "Não foi possível confirmar o disparo. Verifique o GitHub Actions."
        )
    record_module_event(
        module,
        ModuleAuditEvent.EventType.METADATA_SYNC,
        "Atualização segura (CI)",
        f"{repo} — {message}",
        actor=actor,
    )
    return ok, message


def _build_github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "VETTRYX-Hub/1.1.0",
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


def _remaining_sync_seconds() -> float:
    deadline = _github_deadline.get()
    remaining = deadline - monotonic() if deadline is not None else GITHUB_SYNC_SECONDS
    if remaining <= 0:
        raise requests.Timeout
    return remaining


def _github_get(url: str, headers: dict[str, str]) -> requests.Response:
    # O timeout de leitura mede inatividade, não a duração total de um download.
    # Apenas o GET roda fora da thread da view, sem acesso ao ORM ou ao storage.
    remaining = _remaining_sync_seconds()
    future = _github_pool.submit(
        requests.get, url, headers=headers, timeout=GITHUB_TIMEOUT, allow_redirects=True
    )
    try:
        return future.result(timeout=remaining)
    except TimeoutError as exc:
        future.cancel()
        raise requests.Timeout from exc


def _fetch_github_json(url: str, headers: dict[str, str]) -> tuple[int, dict | None]:
    resp = _github_get(url, headers)
    if resp.status_code != HTTP_OK:
        return resp.status_code, None
    data = resp.json()
    return (HTTP_OK, data) if isinstance(data, dict) else (HTTP_OK, None)


def _fetch_github_paginated_list(
    initial_url: str,
    headers: dict[str, str],
    max_pages: int = GITHUB_MAX_RELEASE_PAGES,
) -> list[dict[str, Any]]:
    """Pagina listas da API do GitHub seguindo o header `Link: rel=\"next\"`."""
    all_items: list[dict[str, Any]] = []
    next_url: str | None = initial_url

    for _ in range(max_pages):
        if not next_url:
            break
        resp = _github_get(next_url, headers)
        if resp.status_code != HTTP_OK:
            break
        try:
            page_data = resp.json()
        except ValueError:
            break
        if not isinstance(page_data, list):
            break

        all_items.extend(item for item in page_data if isinstance(item, dict))
        resp_headers = getattr(resp, "headers", None)
        link_header = resp_headers.get("Link") if hasattr(resp_headers, "get") else None
        next_url = _extract_next_link(link_header)

    return all_items


def _fetch_all_github_releases(
    owner: str,
    repo: str,
    headers: dict[str, str],
    max_pages: int = GITHUB_MAX_RELEASE_PAGES,
) -> list[dict[str, Any]]:
    """Pagina todas as releases formais do repositório via GitHub API."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/releases?per_page={GITHUB_RELEASES_PER_PAGE}"
    return _fetch_github_paginated_list(url, headers, max_pages=max_pages)


def _fetch_all_github_tags(
    owner: str,
    repo: str,
    headers: dict[str, str],
    max_pages: int = GITHUB_MAX_RELEASE_PAGES,
) -> list[dict[str, Any]]:
    """Pagina todas as tags Git do repositório (inclusive tags sem release formal)."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/tags?per_page={GITHUB_RELEASES_PER_PAGE}"
    return _fetch_github_paginated_list(url, headers, max_pages=max_pages)


def _merge_releases_and_tags(
    raw_releases: list[dict[str, Any]],
    raw_tags: list[dict[str, Any]],
    owner: str,
    repo: str,
) -> list[dict[str, Any]]:
    """Combina releases formais com tags SemVer que ainda não possuem objeto Release."""
    combined = list(raw_releases)
    seen_versions: set[str] = set()
    for rel in raw_releases:
        ver = str(rel.get("tag_name") or "").strip().lstrip("vV")
        if ver:
            seen_versions.add(ver)

    for tag in raw_tags:
        tag_name = str(tag.get("name") or "").strip()
        version = tag_name.lstrip("vV")
        if not version or version in seen_versions:
            continue
        try:
            parse_semver(version)
        except ValueError:
            continue
        seen_versions.add(version)
        combined.append(
            {
                "tag_name": tag_name,
                "body": "",
                "prerelease": "-" in version,
                "draft": False,
                "published_at": None,
                "assets": [],
                "zipball_url": str(
                    tag.get("zipball_url")
                    or f"{GITHUB_API_BASE}/repos/{owner}/{repo}/zipball/{tag_name}"
                ),
            }
        )

    return combined


def _build_github_download_candidates(
    rel_data: dict[str, Any],
    module_slug: str,
    version: str,
) -> list[tuple[str, str, bool]]:
    """Lista URLs candidatas de download: asset API (privado), browser_download_url e zipball_url."""
    candidates: list[tuple[str, str, bool]] = []
    for asset in rel_data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        asset_name = str(asset.get("name") or "")
        if not asset_name.lower().endswith((".zip", ".tar.gz", ".tgz")):
            continue
        api_asset_url = str(asset.get("url") or "").strip()
        if api_asset_url:
            candidates.append((api_asset_url, asset_name, True))
        browser_url = str(asset.get("browser_download_url") or "").strip()
        if browser_url:
            candidates.append((browser_url, asset_name, False))

    zipball_url = str(rel_data.get("zipball_url") or "").strip()
    if zipball_url:
        candidates.append((zipball_url, f"{module_slug}-{version}.zip", False))
    return candidates


def _download_github_release_artifact(
    rel_data: dict[str, Any],
    module_slug: str,
    version: str,
    headers: dict[str, str],
) -> tuple[bytes, str]:
    """Tenta baixar o artefato da release em ordem de prioridade; retorna `(b'', '')` se falhar."""
    for url, filename, is_api_asset in _build_github_download_candidates(
        rel_data, module_slug, version
    ):
        req_headers = (
            {**headers, "Accept": "application/octet-stream"} if is_api_asset else dict(headers)
        )
        pkg_resp = _github_get(url, req_headers)
        if pkg_resp.status_code == HTTP_OK and pkg_resp.content:
            return pkg_resp.content, filename

    logger.warning(
        "Falha ao baixar artefato da release %s v%s no GitHub; gravando registro histórico sem pacote.",
        module_slug,
        version,
    )
    return b"", ""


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


def _attach_package_safely(release: Release, filename: str, package_bytes: bytes) -> bool:
    """Anexa o pacote na Release tratando falhas de storage para não abortar a gravação."""
    if not package_bytes or not filename:
        return False
    try:
        release.package_file.save(filename, ContentFile(package_bytes), save=False)
    except Exception as exc:
        logger.warning(
            "Falha de storage ao salvar pacote %s da release %s v%s (%s); mantendo registro histórico sem arquivo.",
            filename,
            release.module.slug,
            release.version,
            exc,
        )
        release.package_file = None
        release.sha256 = ""
        release.file_size = 0
        return False
    return True


def _sync_single_github_release(
    module: Module,
    rel_data: dict[str, Any],
    headers: dict[str, str],
) -> tuple[str | None, str]:
    """Processa uma única release do GitHub sem ignorar histórico sem asset."""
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
        if not existing.package_file:
            pkg_bytes, filename = _download_github_release_artifact(
                rel_data, module.slug, version, headers
            )
            if _attach_package_safely(existing, filename, pkg_bytes):
                existing.save()
                changed = True
        return version, ("updated" if changed else "unchanged")

    package_bytes, filename = _download_github_release_artifact(
        rel_data, module.slug, version, headers
    )
    release = Release(
        module=module,
        version=version,
        channel=channel,
        changelog=changelog,
        is_published=True,
        published_at=published_at,
        idle=False,
    )
    _attach_package_safely(release, filename, package_bytes)
    release.save()
    return version, "imported"


def _sync_github_releases(
    module: Module,
    owner: str,
    repo: str,
    headers: dict[str, str],
) -> dict[str, Any]:
    """Importa e atualiza de forma idempotente todas as releases e tags SemVer do GitHub."""
    raw_releases = _fetch_all_github_releases(owner, repo, headers)
    raw_tags = _fetch_all_github_tags(owner, repo, headers)
    combined = _merge_releases_and_tags(raw_releases, raw_tags, owner, repo)

    imported_count = 0
    updated_count = 0
    failed_count = 0

    for rel_data in combined:
        _remaining_sync_seconds()
        try:
            version, outcome = _sync_single_github_release(module, rel_data, headers)
        except requests.RequestException:
            raise
        except Exception as exc:
            failed_count += 1
            logger.warning(
                "Falha ao persistir release %s do módulo %s: %s",
                rel_data.get("tag_name"),
                module.slug,
                exc,
            )
            continue

        if version is None:
            continue
        if outcome == "imported":
            imported_count += 1
        elif outcome == "updated":
            updated_count += 1

    if hasattr(module, "_prefetched_objects_cache"):
        module._prefetched_objects_cache.pop("releases", None)
    latest_rel = module.latest_release

    return {
        "imported": imported_count,
        "updated": updated_count,
        "failed": failed_count,
        "total": imported_count + updated_count,
        "latest_version": latest_rel.version if latest_rel else None,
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


def _format_github_sync_message(
    owner: str,
    repo: str,
    summary: dict[str, Any],
    children_synced: int = 0,
) -> str:
    imported = summary["imported"]
    updated = summary["updated"]
    latest_version = summary["latest_version"]
    if imported and updated:
        base_msg = (
            f"Sincronizado com GitHub ({owner}/{repo}): "
            f"{imported} release(s) importada(s) e {updated} atualizada(s)."
        )
    elif imported:
        if imported == 1 and latest_version:
            base_msg = f"Sincronizado com GitHub ({owner}/{repo}) e release v{latest_version} importada!"
        else:
            base_msg = f"Sincronizado com GitHub ({owner}/{repo}): {imported} release(s) importada(s)."
    elif updated:
        base_msg = f"Sincronizado com GitHub ({owner}/{repo}): {updated} release(s) atualizada(s)."
    elif latest_version:
        base_msg = f"Sincronizado com GitHub ({owner}/{repo}). Releases já estavam atualizadas (v{latest_version})."
    else:
        base_msg = f"Metadados sincronizados com GitHub ({owner}/{repo})."

    if children_synced > 0:
        return f"{base_msg} {children_synced} addon(s) filho(s) também sincronizado(s)."
    return base_msg


def _propagate_github_sync_to_children(module: Module, *, actor: str) -> int:
    if not module.is_core:
        return 0
    children_synced = 0
    child_addons = module.addons.filter(idle=False).exclude(repository_url="")
    for addon in child_addons:
        if inherits_github_repository(addon):
            continue
        child_res = _sync_module_from_github(addon, actor=actor, propagate_children=False)
        if child_res.get("ok"):
            children_synced += 1
    return children_synced


def _fail_github_sync(
    module: Module,
    message: str,
    *,
    actor: str,
) -> dict[str, Any]:
    record_module_event(
        module,
        ModuleAuditEvent.EventType.GITHUB_SYNC,
        title="Sincronização com GitHub falhou",
        details=message,
        actor=actor,
    )
    return {
        "ok": False,
        "message": message,
        "release_imported": False,
        "releases_imported": 0,
        "releases_updated": 0,
        "children_synced": 0,
    }


def sync_module_from_github(
    module: Module,
    *,
    actor: str = "Sistema",
    propagate_children: bool = True,
) -> dict[str, Any]:
    token = _github_deadline.set(monotonic() + GITHUB_SYNC_SECONDS)
    try:
        return _sync_module_from_github(module, actor=actor, propagate_children=propagate_children)
    except requests.Timeout:
        message = "Tempo limite de comunicação com o GitHub excedido. Tente novamente em instantes."
    except requests.RequestException:
        message = "Falha de conexão com a API do GitHub. Tente novamente em instantes."
    finally:
        _github_deadline.reset(token)
    return _fail_github_sync(module, message, actor=actor)


def _sync_module_from_github(
    module: Module,
    *,
    actor: str = "Sistema",
    propagate_children: bool = True,
) -> dict[str, Any]:
    """
    Sincroniza metadados do repositório GitHub, importa/atualiza todas as releases
    e tags SemVer de forma idempotente, registra evento em ModuleAuditEvent e propaga
    para addons filhos com repositório próprio.
    """
    if inherits_github_repository(module):
        # As releases ficam no pai. Uma ação no filho não deve sincronizar os irmãos.
        module = module.parent_core
        propagate_children = False
    target_url = github_repository_url(module)
    owner_repo = extract_github_owner_repo(target_url)
    if owner_repo is None:
        return _fail_github_sync(
            module,
            "Informe uma URL válida do GitHub (ex.: https://github.com/vettryx/repo) antes de sincronizar.",
            actor=actor,
        )

    owner, repo = owner_repo
    headers = _build_github_headers()
    status_code, repo_data = _fetch_github_json(f"{GITHUB_API_BASE}/repos/{owner}/{repo}", headers)
    if status_code != HTTP_OK or not repo_data:
        return _fail_github_sync(
            module,
            (
                f"GitHub retornou HTTP {status_code} ao consultar {owner}/{repo}. "
                "Verifique a URL ou configure GITHUB_TOKEN para repositórios privados."
            ),
            actor=actor,
        )

    _apply_github_repo_fields(module, repo_data, target_url)
    summary = _sync_github_releases(module, owner, repo, headers)
    imported = summary["imported"]
    updated = summary["updated"]
    failed = summary["failed"]
    latest_version = summary["latest_version"]

    stack_lang = (module.tech_stack or {}).get("language") if isinstance(module.tech_stack, dict) else ""
    detail_parts = [
        f"Repositório: {owner}/{repo}",
        f"Importadas: {imported}",
        f"Atualizadas: {updated}",
    ]
    if failed:
        detail_parts.append(f"Avisos: {failed}")
    if latest_version:
        detail_parts.append(f"Última versão: v{latest_version}")
    if stack_lang:
        detail_parts.append(f"Stack detectada: {stack_lang}")
    record_module_event(
        module,
        ModuleAuditEvent.EventType.GITHUB_SYNC,
        title=f"Sincronização com GitHub ({owner}/{repo})",
        details=" | ".join(detail_parts),
        actor=actor,
    )

    children_synced = (
        _propagate_github_sync_to_children(module, actor=actor) if propagate_children else 0
    )

    return {
        "ok": True,
        "message": _format_github_sync_message(owner, repo, summary, children_synced=children_synced),
        "release_imported": imported > 0,
        "releases_imported": imported,
        "releases_updated": updated,
        "release_version": latest_version,
        "children_synced": children_synced,
    }
