"""
==============================================================================
Módulo: Administração (Admin)
Caminho: apps/modules/admin.py
==============================================================================
"""

from django.contrib import admin

from .models import Module, ModuleAuditEvent


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "platform",
        "module_type",
        "parent_core",
        "declared_version",
        "slug",
        "repository_url",
        "metadata_synced_at",
        "idle",
    )
    list_filter = ("platform", "module_type", "parent_core", "idle")
    list_select_related = ("platform", "module_type", "parent_core")
    search_fields = ("name", "slug", "repository_url", "parent_core__name", "parent_core__slug")
    ordering = ("platform", "name")
    filter_horizontal = ("depends_on",)
    readonly_fields = ("metadata_synced_at",)

    # Preenche o slug automaticamente enquanto você digita o nome
    prepopulated_fields = {"slug": ("name",)}

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "parent_core":
            kwargs["queryset"] = Module.objects.filter(
                module_type__name__istartswith="core"
            ).select_related("platform", "module_type")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(ModuleAuditEvent)
class ModuleAuditEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "module", "event_type", "title", "actor")
    list_filter = ("event_type", "module")
    list_select_related = ("module",)
    search_fields = ("title", "details", "actor", "module__name", "module__slug")
    ordering = ("-created_at", "-id")
    readonly_fields = ("created_at",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
