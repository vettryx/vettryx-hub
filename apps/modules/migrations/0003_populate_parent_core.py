# Generated for VETTRYX Hub v0.8.0 — Data migration de hierarquia Core/Addon

from django.db import migrations

PREFERRED_CORE_SLUGS = ("vettryx-os-core", "vettryx-wp-core")


def _is_core_type(module_type_name: str) -> bool:
    return (module_type_name or "").strip().lower().startswith("core")


def populate_parent_core(apps, schema_editor):
    Module = apps.get_model("modules", "Module")

    cores_by_platform: dict[int, list] = {}
    all_modules = list(Module.objects.select_related("module_type", "platform").order_by("pk"))

    for mod in all_modules:
        if _is_core_type(mod.module_type.name):
            cores_by_platform.setdefault(mod.platform_id, []).append(mod)

    # Seleciona o Core preferencial por plataforma (prioriza slugs oficiais e módulos ativos)
    best_core_by_platform: dict[int, int] = {}
    for platform_id, candidates in cores_by_platform.items():
        candidates.sort(
            key=lambda m: (
                0 if m.slug in PREFERRED_CORE_SLUGS else 1,
                0 if not m.idle else 1,
                m.pk,
            )
        )
        best_core_by_platform[platform_id] = candidates[0].pk

    for mod in all_modules:
        if _is_core_type(mod.module_type.name):
            continue
        if mod.parent_core_id is not None:
            continue
        core_id = best_core_by_platform.get(mod.platform_id)
        if core_id and core_id != mod.pk:
            mod.parent_core_id = core_id
            mod.save(update_fields=["parent_core"])


class Migration(migrations.Migration):
    dependencies = [
        ("modules", "0002_module_parent_core"),
    ]

    operations = [
        migrations.RunPython(populate_parent_core, migrations.RunPython.noop),
    ]
