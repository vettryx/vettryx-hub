"""
==============================================================================
Módulo: Histórico de Versões da Plataforma (Changelog Data)
Caminho: apps/common/changelog_data.py
==============================================================================

A fonte única da verdade do histórico de versões é o arquivo `CHANGELOG.md`
na raiz do repositório. Este módulo faz o parse (com cache) desse arquivo e
expõe a mesma estrutura de dicts usada pelo pop-up "Novidades da Atualização"
e pela página `/changelog/`.

Formato esperado do `CHANGELOG.md`:

    ## [0.16.0] - 2026-12-15 — Título da versão
    > Resumo objetivo da versão.

    ### Correção
    - Texto da nota.
"""

from __future__ import annotations

import copy
import functools
import re
from pathlib import Path
from typing import Any

CHANGELOG_PATH = Path(__file__).resolve().parents[2] / "CHANGELOG.md"
CHANGELOG_ARCHIVE_DIR = Path(__file__).resolve().parents[2] / "docs" / "changelogs"
_ARCHIVE_MAJOR_RE = re.compile(r"^CHANGELOG-v(\d+)\.md$")

ALLOWED_NOTE_CATEGORIES = (
    "Novidade",
    "Melhoria",
    "Correção",
    "Infra & Segurança",
)

_RELEASE_HEADING_RE = re.compile(
    r"^##\s+\[(?P<version>[^\]]+)\]\s+-\s+(?P<date>\d{4}-\d{2}-\d{2})(?:\s+—\s+(?P<title>.+?))?\s*$"
)
_CATEGORY_HEADING_RE = re.compile(r"^###\s+(?P<category>.+?)\s*$")
_STABLE_MIN_MAJOR = 1


def _channel_for_version(version: str) -> str:
    """Deriva o canal: `pre-release` para 0.x.x e `stable` para 1.0.0+."""
    major_part = version.split(".", 1)[0]
    major = int(major_part) if major_part.isdigit() else 0
    return "stable" if major >= _STABLE_MIN_MAJOR else "pre-release"


def parse_changelog_markdown(content: str) -> list[dict[str, Any]]:
    """Converte o conteúdo do `CHANGELOG.md` na lista estruturada de releases."""
    releases: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    category: str | None = None

    for raw_line in content.splitlines():
        line = raw_line.strip()

        heading = _RELEASE_HEADING_RE.match(line)
        if heading:
            # O workflow update-ui-core gera apenas versão, data e uma lista de notas.
            compact = heading.group("title") is None
            current = {
                "version": heading.group("version").strip().lstrip("vV"),
                "title": heading.group("title") or "Atualização de dependências",
                "channel": "",
                "released_at": heading.group("date"),
                "summary": "",
                "notes": [],
            }
            current["channel"] = _channel_for_version(current["version"])
            releases.append(current)
            category = "Melhoria" if compact else None
            continue

        if current is None:
            continue

        if line.startswith(">"):
            summary_part = line.lstrip(">").strip()
            current["summary"] = f"{current['summary']} {summary_part}".strip()
            continue

        category_match = _CATEGORY_HEADING_RE.match(line)
        if category_match:
            category = category_match.group("category")
            continue

        if line.startswith("- ") and category:
            if compact and not current["summary"]:
                current["summary"] = line[2:].strip()
            current["notes"].append({"category": category, "text": line[2:].strip()})

    return releases


def _archive_sort_key(path: Path) -> int:
    match = _ARCHIVE_MAJOR_RE.match(path.name)
    return int(match.group(1)) if match else -1


@functools.lru_cache(maxsize=1)
def _load_platform_releases() -> tuple[dict[str, Any], ...]:
    releases: list[dict[str, Any]] = []
    seen_versions: set[str] = set()

    if CHANGELOG_PATH.is_file():
        for item in parse_changelog_markdown(CHANGELOG_PATH.read_text(encoding="utf-8")):
            if item["version"] not in seen_versions:
                seen_versions.add(item["version"])
                releases.append(item)

    if CHANGELOG_ARCHIVE_DIR.is_dir():
        archive_files = sorted(
            CHANGELOG_ARCHIVE_DIR.glob("CHANGELOG-v*.md"),
            key=_archive_sort_key,
            reverse=True,
        )
        for archive_file in archive_files:
            for item in parse_changelog_markdown(archive_file.read_text(encoding="utf-8")):
                if item["version"] not in seen_versions:
                    seen_versions.add(item["version"])
                    releases.append(item)

    return tuple(releases)


def clear_changelog_cache() -> None:
    """Limpa o cache do parse (útil em testes que alteram o `CHANGELOG.md`)."""
    _load_platform_releases.cache_clear()


def get_platform_releases() -> list[dict[str, Any]]:
    """Retorna cópia do histórico completo (mais recente primeiro)."""
    return copy.deepcopy(list(_load_platform_releases()))


def get_latest_release() -> dict[str, Any]:
    """Retorna cópia da release mais recente."""
    return copy.deepcopy(_load_platform_releases()[0])


def get_current_version() -> str:
    """Retorna a versão corrente da plataforma (topo do `CHANGELOG.md`)."""
    return _load_platform_releases()[0]["version"]


def __getattr__(name: str) -> Any:
    # Compatibilidade retroativa: `PLATFORM_RELEASES` agora é derivado do CHANGELOG.md.
    if name == "PLATFORM_RELEASES":
        return get_platform_releases()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
