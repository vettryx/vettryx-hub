"""
==============================================================================
Módulo: Administração (Admin)
Caminho: apps/licenses/admin.py
==============================================================================

Registra o modelo de licenças e suas permissões no painel administrativo.
Adiciona ações customizadas para gestão do ciclo de vida das chaves de API.
"""

import uuid

from django.contrib import admin, messages
from django.utils.translation import ngettext

from .models import License, LicenseModulePermission


# --- AÇÕES CUSTOMIZADAS (Issue #11) ---
@admin.action(description="Gerar Nova Chave de API (Revogar Atual)")
def generate_new_api_key(modeladmin, request, queryset):
    """
    Rotaciona a api_key (UUID) para as licenças selecionadas, revogando
    imediatamente a chave antiga sem alterar a PK nem perder permissões ou logs.
    """
    updated_count = 0
    for license_obj in queryset:
        license_obj.api_key = uuid.uuid4()
        license_obj.save(update_fields=["api_key"])
        updated_count += 1

    # Feedback visual verde no painel após a ação
    modeladmin.message_user(
        request,
        ngettext(
            "Nova chave de API gerada com sucesso para %d licença.",
            "Novas chaves de API geradas com sucesso para %d licenças.",
            updated_count,
        )
        % updated_count,
        messages.SUCCESS,
    )


# --- CONFIGURAÇÃO VISUAL DO PAINEL ---
class LicenseModulePermissionInline(admin.TabularInline):
    """Permite gerenciar as permissões (Feature Toggles) na tela da licença."""

    model = LicenseModulePermission
    extra = 1


@admin.register(License)
class LicenseAdmin(admin.ModelAdmin):
    readonly_fields = ("uuid", "api_key", "last_seen_at")
    list_display = (
        "uuid",
        "api_key",
        "client",
        "site_url",
        "environment",
        "installed_version",
        "last_seen_at",
        "expiration_date",
        "idle",
    )
    list_filter = ("idle", "environment", "client")
    search_fields = ("uuid", "api_key", "site_url", "client__name", "installed_version")
    ordering = ("-expiration_date",)
    inlines = [LicenseModulePermissionInline]
    actions = [generate_new_api_key]
