"""
==============================================================================
Módulo: Administração (Admin)
Caminho: apps/modules/admin.py
==============================================================================
"""

from django.contrib import admin

from .models import Module


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "platform",
        "module_type",
        "parent_core",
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
