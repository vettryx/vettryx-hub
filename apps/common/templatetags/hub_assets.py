"""Carregamento dos scripts externos e estáticos do Hub."""

from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def hub_script(path, *, defer=False):
    src = path if path.startswith("https://") else static(path)
    tag = '<script defer src="{}"></script>' if defer else '<script src="{}"></script>'
    return format_html(tag, src)


@register.filter
def modal_release(release):
    """Mantém o resumo no histórico e evita repetir as notas no modal."""
    return {**release, "summary": ""}
