# Generated for VETTRYX Hub v0.8.0 — Data migration de core_module em licenças

from django.db import migrations


def _is_core_type(module_type_name: str) -> bool:
    return (module_type_name or "").strip().lower().startswith("core")


def populate_license_core_module(apps, schema_editor):
    License = apps.get_model("licenses", "License")
    LicenseModulePermission = apps.get_model("licenses", "LicenseModulePermission")
    Module = apps.get_model("modules", "Module")

    cores_by_platform: dict[int, int] = {}
    for mod in (
        Module.objects.select_related("module_type")
        .filter(idle=False)
        .order_by("pk")
    ):
        if _is_core_type(mod.module_type.name) and mod.platform_id not in cores_by_platform:
            cores_by_platform[mod.platform_id] = mod.pk

    for lic in License.objects.filter(core_module__isnull=True):
        perms = list(
            LicenseModulePermission.objects.filter(license_id=lic.pk)
            .select_related("module", "module__module_type")
            .order_by("-is_enabled", "idle", "pk")
        )
        resolved_core_id = None

        # 1. Core diretamente habilitado/vinculado na licença
        for perm in perms:
            if _is_core_type(perm.module.module_type.name):
                resolved_core_id = perm.module_id
                break

        # 2. parent_core de algum addon vinculado
        if resolved_core_id is None:
            for perm in perms:
                if perm.module.parent_core_id:
                    resolved_core_id = perm.module.parent_core_id
                    break

        # 3. Fallback: Core da mesma plataforma do primeiro módulo vinculado
        if resolved_core_id is None:
            for perm in perms:
                candidate = cores_by_platform.get(perm.module.platform_id)
                if candidate is not None:
                    resolved_core_id = candidate
                    break

        if resolved_core_id is not None:
            lic.core_module_id = resolved_core_id
            lic.save(update_fields=["core_module"])


class Migration(migrations.Migration):
    dependencies = [
        ("licenses", "0007_license_core_module"),
        ("modules", "0003_populate_parent_core"),
    ]

    operations = [
        migrations.RunPython(populate_license_core_module, migrations.RunPython.noop),
    ]
