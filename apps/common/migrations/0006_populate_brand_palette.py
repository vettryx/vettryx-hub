# Generated for VETTRYX Hub v0.9.0 — Data migration de paleta dinâmica em BrandTheme

from django.db import migrations


def populate_brand_palette(apps, schema_editor):
    BrandTheme = apps.get_model("common", "BrandTheme")
    for theme in BrandTheme.objects.all():
        if theme.palette:
            continue
        theme.palette = [
            {"name": "Primária", "role": "primary", "hex": (theme.primary_color or "#023047").strip().upper()},
            {"name": "Destaque", "role": "accent", "hex": (theme.accent_color or "#39E74F").strip().upper()},
            {"name": "Secundária", "role": "secondary", "hex": (theme.secondary_color or "#00C2FF").strip().upper()},
            {"name": "Superfície", "role": "surface", "hex": (theme.surface_color or "#F0F8FF").strip().upper()},
            {"name": "Neutra", "role": "muted", "hex": (theme.muted_color or "#64748B").strip().upper()},
        ]
        theme.save(update_fields=["palette"])


class Migration(migrations.Migration):
    dependencies = [
        ("common", "0005_brandtheme_palette"),
    ]

    operations = [
        migrations.RunPython(populate_brand_palette, migrations.RunPython.noop),
    ]
