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
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils.translation import ngettext
from modules.models import Module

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
class LicenseModulePermissionInlineFormSet(BaseInlineFormSet):
    """Valida integridade Core/Addon em conjunto no inline do Django Admin."""

    def _collect_modules(self, license_core):
        active_modules = []
        deactivated_core_ids = set()

        for form in self.forms:
            cleaned = getattr(form, "cleaned_data", None)
            if not cleaned or cleaned.get("DELETE"):
                continue
            module = cleaned.get("module")
            if module is None:
                continue

            if license_core is not None and module.pk != license_core.pk:
                if (
                    module.parent_core_id != license_core.pk
                    or module.platform_id != license_core.platform_id
                ):
                    raise ValidationError(
                        f"O módulo '{module.name}' não pertence ao Core Base "
                        f"'{license_core.name}' configurado nesta licença."
                    )

            if cleaned.get("is_enabled", False) and not cleaned.get("idle", False):
                active_modules.append(module)
            elif module.is_core:
                deactivated_core_ids.add(module.pk)

        return active_modules, deactivated_core_ids

    def clean(self):
        super().clean()
        if any(self.errors):
            return

        license_core = getattr(self.instance, "core_module", None)
        active_modules, deactivated_core_ids = self._collect_modules(license_core)

        if len({mod.platform_id for mod in active_modules}) > 1:
            raise ValidationError(
                "Não é permitido misturar módulos de plataformas diferentes na mesma licença."
            )

        cores = {
            mod.pk if mod.is_core else mod.parent_core_id
            for mod in active_modules
            if mod.is_core or mod.parent_core_id
        }
        if len(cores) > 1:
            raise ValidationError(
                "Não é permitido misturar módulos de Cores diferentes na mesma licença."
            )

        if any(
            not mod.is_core and mod.parent_core_id in deactivated_core_ids
            for mod in active_modules
        ):
            raise ValidationError(
                "Não é possível desativar o Core Pai enquanto houver addons filhos ativos."
            )


class LicenseModulePermissionInline(admin.TabularInline):
    """Permite gerenciar as permissões (Feature Toggles) na tela da licença."""

    model = LicenseModulePermission
    formset = LicenseModulePermissionInlineFormSet
    extra = 1


@admin.register(License)
class LicenseAdmin(admin.ModelAdmin):
    readonly_fields = ("uuid", "api_key", "last_seen_at")
    list_display = (
        "uuid",
        "api_key",
        "client",
        "core_module",
        "site_url",
        "environment",
        "installed_version",
        "last_seen_at",
        "expiration_date",
        "idle",
    )
    list_filter = ("idle", "environment", "core_module", "client")
    list_select_related = ("client", "core_module")
    search_fields = (
        "uuid",
        "api_key",
        "site_url",
        "client__name",
        "core_module__name",
        "installed_version",
    )
    ordering = ("-expiration_date",)
    inlines = [LicenseModulePermissionInline]
    actions = [generate_new_api_key]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "core_module":
            kwargs["queryset"] = Module.objects.filter(
                module_type__name__istartswith="core"
            ).select_related("platform", "module_type")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
