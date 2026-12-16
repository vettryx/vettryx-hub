# Generated for VETTRYX Hub v0.18.0 — Migração de BrandTheme legado para vettryx_ui_core

from django.db import migrations


def _extract_hex_palette(old_theme) -> list[str]:
    """Extrai a lista de cores hexadecimais (#RRGGBB) do BrandTheme legado."""
    colors: list[str] = []
    raw_palette = getattr(old_theme, "palette", None)
    if isinstance(raw_palette, list):
        for item in raw_palette:
            if isinstance(item, dict) and item.get("hex"):
                colors.append(str(item["hex"]).strip().upper())
            elif isinstance(item, str) and item.strip():
                colors.append(item.strip().upper())
    if not colors:
        for attr in (
            "primary_color",
            "accent_color",
            "secondary_color",
            "surface_color",
            "muted_color",
        ):
            val = getattr(old_theme, attr, "")
            if val:
                colors.append(str(val).strip().upper())
    return colors or ["#023047", "#39E74F", "#00C2FF", "#F0F8FF", "#64748B"]


def migrate_brandtheme_to_ui_core(apps, schema_editor):
    """Copia o BrandTheme ativo de common para vettryx_ui_core se este estiver vazio."""
    LegacyBrandTheme = apps.get_model("common", "BrandTheme")
    UIBrandTheme = apps.get_model("vettryx_ui_core", "BrandTheme")

    if UIBrandTheme.objects.exists():
        return

    legacy = (
        LegacyBrandTheme.objects.filter(is_active=True).order_by("-updated_at").first()
        or LegacyBrandTheme.objects.order_by("-updated_at").first()
    )
    if legacy is None:
        return

    default_mode = legacy.default_mode if legacy.default_mode in ("light", "dark", "system") else "dark"

    UIBrandTheme.objects.create(
        name=legacy.brand_name or "VETTRYX Hub",
        tagline="Control Plane",
        is_active=True,
        default_mode=default_mode,
        palette=_extract_hex_palette(legacy),
        logo_light=legacy.logo_light or None,
        logo_dark=legacy.logo_dark or None,
        favicon=legacy.favicon or None,
    )


def reverse_noop(apps, schema_editor):
    """Reversão segura: mantém registros existentes sem destruição de dados."""


class Migration(migrations.Migration):
    dependencies = [
        ("common", "0007_userchangelogstate"),
        ("vettryx_ui_core", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(migrate_brandtheme_to_ui_core, reverse_noop),
    ]
