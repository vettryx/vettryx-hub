"""
==============================================================================
Módulo: Context Processors (Common)
Caminho: apps/common/context_processors.py
==============================================================================

Injeta os Design Tokens do tema ativo (`BrandTheme`) em todos os templates,
garantindo fallback seguro para o padrão oficial VETTRYX Tech.
"""

from common.models import BrandTheme


def brand_theme(request):
    """Disponibiliza `brand_theme` globalmente no contexto dos templates."""
    return {"brand_theme": BrandTheme.get_active()}
