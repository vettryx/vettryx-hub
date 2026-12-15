"""
==============================================================================
Módulo: Administração (Admin)
Caminho: apps/common/admin.py
==============================================================================

Registra os modelos de domínio (tabelas auxiliares) no painel administrativo
do Django para fácil gerenciamento (CRUD) via interface web.
"""

from django.contrib import admin

from .models import (
    AuxContactType,
    AuxModuleType,
    AuxPlatform,
    BrandTheme,
    UserChangelogState,
)


@admin.register(UserChangelogState)
class UserChangelogStateAdmin(admin.ModelAdmin):
    list_display = ("user", "last_seen_version", "updated_at")
    search_fields = ("user__username", "last_seen_version")
    readonly_fields = ("updated_at",)


@admin.register(BrandTheme)
class BrandThemeAdmin(admin.ModelAdmin):
    list_display = (
        "brand_name",
        "primary_color",
        "accent_color",
        "default_mode",
        "is_active",
        "updated_at",
    )
    list_filter = ("is_active", "default_mode")
    search_fields = ("brand_name",)
    readonly_fields = ("updated_at",)


@admin.register(AuxContactType)
class AuxContactTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "idle", "notes")
    list_filter = ("category", "idle")
    search_fields = ("name",)
    ordering = ("name",)


@admin.register(AuxModuleType)
class AuxModuleTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "idle", "notes")
    list_filter = ("idle",)
    search_fields = ("name",)
    ordering = ("name",)


@admin.register(AuxPlatform)
class AuxPlatformAdmin(admin.ModelAdmin):
    list_display = ("name", "idle", "notes")
    list_filter = ("idle",)
    search_fields = ("name",)
    ordering = ("name",)
