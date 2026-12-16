"""
==============================================================================
Módulo: Template Tags e Filtros Seguros de Release Notes
Caminho: apps/releases/templatetags/release_extras.py
==============================================================================

Converte Markdown básico de notas de versão (`###`, `####`, listas `-`/`*`,
citações `>`, `**negrito**`, `` `código` `` e links `https://`) em HTML limpo,
escapando HTML bruto contra XSS e sem qualquer atributo `style` inline.
"""

from __future__ import annotations

import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

_CODE_SPAN_RE = re.compile(r"`([^`]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")


def _render_inline(escaped_text: str) -> str:
    """Renderiza código inline, links seguros (`http(s)://`) e negrito sobre texto escapado."""
    code_tokens: list[str] = []

    def _stash_code(match: re.Match[str]) -> str:
        idx = len(code_tokens)
        code_tokens.append(f'<code class="ui-md-code">{match.group(1)}</code>')
        return f"\x00CODE{idx}\x00"

    text = _CODE_SPAN_RE.sub(_stash_code, escaped_text)
    text = _LINK_RE.sub(
        r'<a href="\2" target="_blank" rel="noopener noreferrer" class="ui-md-link">\1</a>',
        text,
    )
    text = _BOLD_RE.sub(r"<strong>\1</strong>", text)

    for idx, code_html in enumerate(code_tokens):
        text = text.replace(f"\x00CODE{idx}\x00", code_html)
    return text


def _flush_paragraph(lines: list[str], blocks: list[str]) -> None:
    if lines:
        blocks.append(f'<p class="ui-md-p">{"<br>".join(lines)}</p>')
        lines.clear()


def _flush_list(items: list[str], blocks: list[str]) -> None:
    if items:
        blocks.append(f'<ul class="ui-md-list">{"".join(items)}</ul>')
        items.clear()


def _flush_quote(lines: list[str], blocks: list[str]) -> None:
    if lines:
        blocks.append(f'<blockquote class="ui-md-quote">{"<br>".join(lines)}</blockquote>')
        lines.clear()


@register.filter(name="render_release_inline")
def render_release_inline(value: str | None) -> str:
    """Converte apenas formatação inline segura (`código`, **negrito**, links http/https)."""
    raw = (value or "").strip()
    if not raw:
        return ""
    return mark_safe(_render_inline(escape(raw)))  # noqa: S308


@register.filter(name="render_release_notes")
def render_release_notes(value: str | None) -> str:
    """Converte Markdown básico de release notes em HTML limpo e sanitizado contra XSS."""
    raw = (value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return ""

    blocks: list[str] = []
    paragraph_lines: list[str] = []
    list_items: list[str] = []
    quote_lines: list[str] = []

    for raw_line in raw.split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            _flush_paragraph(paragraph_lines, blocks)
            _flush_list(list_items, blocks)
            _flush_quote(quote_lines, blocks)
            continue

        escaped = escape(stripped)

        if stripped.startswith("#### "):
            _flush_paragraph(paragraph_lines, blocks)
            _flush_list(list_items, blocks)
            _flush_quote(quote_lines, blocks)
            blocks.append(f'<h4 class="ui-md-h4">{_render_inline(escape(stripped[5:].strip()))}</h4>')
        elif stripped.startswith(("### ", "## ", "# ")):
            _flush_paragraph(paragraph_lines, blocks)
            _flush_list(list_items, blocks)
            _flush_quote(quote_lines, blocks)
            content = stripped.split(" ", 1)[1].strip()
            blocks.append(f'<h3 class="ui-md-h3">{_render_inline(escape(content))}</h3>')
        elif stripped.startswith(("- ", "* ")):
            _flush_paragraph(paragraph_lines, blocks)
            _flush_quote(quote_lines, blocks)
            list_items.append(f"<li>{_render_inline(escape(stripped[2:].strip()))}</li>")
        elif stripped.startswith("> "):
            _flush_paragraph(paragraph_lines, blocks)
            _flush_list(list_items, blocks)
            quote_lines.append(_render_inline(escape(stripped[2:].strip())))
        else:
            _flush_list(list_items, blocks)
            _flush_quote(quote_lines, blocks)
            paragraph_lines.append(_render_inline(escaped))

    _flush_paragraph(paragraph_lines, blocks)
    _flush_list(list_items, blocks)
    _flush_quote(quote_lines, blocks)

    return mark_safe(f'<div class="ui-md-content">{"".join(blocks)}</div>')  # noqa: S308
