# Generated for VETTRYX Hub v1.0.3 — Backfill idempotente de ModuleAuditEvent

from django.db import migrations


def populate_initial_module_audit_events(apps, schema_editor):
    """Popula eventos históricos iniciais para módulos e releases já existentes sem timeline."""
    Module = apps.get_model("modules", "Module")
    ModuleAuditEvent = apps.get_model("modules", "ModuleAuditEvent")
    Release = apps.get_model("releases", "Release")

    for mod in Module.objects.select_related("platform", "module_type").all():
        if ModuleAuditEvent.objects.filter(module_id=mod.pk).exists():
            continue

        ModuleAuditEvent.objects.create(
            module_id=mod.pk,
            event_type="created",
            title=f"Módulo '{mod.name}' cadastrado",
            details=f"Plataforma: {mod.platform.name} | Tipo: {mod.module_type.name}",
            actor="Sistema",
        )

        if mod.metadata_synced_at:
            has_repo = bool((mod.repository_url or "").strip())
            event_type = "github_sync" if has_repo else "metadata_sync"
            title = (
                f"Sincronização com GitHub ({mod.slug})"
                if has_repo
                else "Auditoria técnica registrada"
            )
            stack_lang = (
                (mod.tech_stack or {}).get("language")
                if isinstance(mod.tech_stack, dict)
                else ""
            )
            monitored = len(mod.dependencies_health) if isinstance(mod.dependencies_health, list) else 0
            detail_parts = []
            if mod.repository_url:
                detail_parts.append(f"Repositório: {mod.repository_url}")
            if stack_lang:
                detail_parts.append(f"Stack: {stack_lang}")
            if monitored:
                detail_parts.append(f"Bibliotecas monitoradas: {monitored}")
            sync_ev = ModuleAuditEvent.objects.create(
                module_id=mod.pk,
                event_type=event_type,
                title=title,
                details=" | ".join(detail_parts),
                actor="Sistema",
            )
            ModuleAuditEvent.objects.filter(pk=sync_ev.pk).update(created_at=mod.metadata_synced_at)

        published_releases = Release.objects.filter(
            module_id=mod.pk,
            is_published=True,
            idle=False,
        ).order_by("created_at", "id")
        for rel in published_releases:
            rel_details = (
                f"Histórico sincronizado (SHA-256: {rel.sha256[:16]}...)"
                if rel.sha256
                else "Release histórica registrada no catálogo."
            )
            rel_ev = ModuleAuditEvent.objects.create(
                module_id=mod.pk,
                event_type="release_published",
                title=f"Release v{rel.version} ({rel.channel}) publicada",
                details=rel_details,
                actor="Sistema",
            )
            target_dt = rel.published_at or rel.created_at
            if target_dt is not None:
                ModuleAuditEvent.objects.filter(pk=rel_ev.pk).update(created_at=target_dt)


def reverse_noop(apps, schema_editor):
    """Reversão segura sem remoção destrutiva de eventos de auditoria."""


class Migration(migrations.Migration):
    dependencies = [
        ("modules", "0006_moduleauditevent"),
        ("releases", "0002_alter_release_package_file"),
    ]

    operations = [
        migrations.RunPython(populate_initial_module_audit_events, reverse_noop),
    ]
