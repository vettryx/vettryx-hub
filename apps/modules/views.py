"""
==============================================================================
Módulo: Visualizações Web de Módulos (Modules Views)
Caminho: apps/modules/views.py
==============================================================================
"""

import json

from common.models import AuxModuleType, AuxPlatform
from common.views import (
    CommonCreateView,
    CommonDeleteView,
    CommonListView,
    CommonUpdateView,
    StaffRequiredMixin,
)
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View

from modules.forms import ModuleForm
from modules.models import Module


class ModuleHierarchyContextMixin:
    """Fornece metadados dos Cores e tipos Core em JSON para filtro dinâmico no front-end."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        core_type_ids = list(
            AuxModuleType.objects.filter(idle=False, name__istartswith="core").values_list(
                "pk", flat=True
            )
        )
        core_filter = Q(module_type__name__istartswith="core", idle=False)
        obj = getattr(self, "object", None)
        if obj and obj.parent_core_id:
            core_filter |= Q(pk=obj.parent_core_id)

        cores_qs = (
            Module.objects.filter(core_filter)
            .select_related("platform", "module_type")
            .order_by("platform__name", "name")
        )
        if obj and obj.pk:
            cores_qs = cores_qs.exclude(pk=obj.pk)

        core_options = [
            {
                "id": str(core.pk),
                "platform_id": str(core.platform_id),
                "label": str(core),
            }
            for core in cores_qs
        ]
        context["core_type_ids_json"] = json.dumps([str(pk) for pk in core_type_ids])
        context["core_modules_json"] = json.dumps(core_options)
        return context


class ModuleListView(CommonListView):
    model = Module
    template_name = "modules/list.html"
    partial_template_name = "modules/partials/table.html"
    title = "Catálogo de Módulos"
    active_menu = "modules"
    allowed_ordering = (
        "name",
        "slug",
        "platform__name",
        "module_type__name",
        "parent_core__name",
        "idle",
    )
    default_ordering = "name"
    search_config = [
        {"name": "q", "type": "text", "label": "Buscar", "fields": ["name", "slug"]},
        {"name": "platform", "type": "select", "label": "Plataforma"},
        {"name": "module_type", "type": "select", "label": "Tipo"},
        {"name": "parent_core", "type": "select", "label": "Core Pai"},
        {"name": "idle", "type": "boolean", "label": "Status"},
    ]

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("platform", "module_type", "parent_core")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["platforms"] = AuxPlatform.objects.filter(idle=False).order_by("name")
        context["module_types"] = AuxModuleType.objects.filter(idle=False).order_by("name")
        context["core_modules"] = (
            Module.objects.filter(module_type__name__istartswith="core", idle=False)
            .select_related("platform")
            .order_by("platform__name", "name")
        )
        return context


class ModuleCreateView(ModuleHierarchyContextMixin, CommonCreateView):
    model = Module
    form_class = ModuleForm
    template_name = "modules/form.html"
    title = "Novo Módulo"
    active_menu = "modules"
    return_url = reverse_lazy("modules:list")
    success_url = reverse_lazy("modules:list")


class ModuleUpdateView(ModuleHierarchyContextMixin, CommonUpdateView):
    model = Module
    form_class = ModuleForm
    template_name = "modules/form.html"
    title = "Editar Módulo"
    active_menu = "modules"
    return_url = reverse_lazy("modules:list")
    success_url = reverse_lazy("modules:list")


class ModuleToggleIdleView(StaffRequiredMixin, View):
    """Alterna o estado lógico (Ativo/Inativo) de um módulo."""

    def post(self, request, pk, *args, **kwargs):
        module = get_object_or_404(Module, pk=pk)
        module.idle = not module.idle
        module.save(update_fields=["idle"])
        state_label = "inativado" if module.idle else "reativado"
        messages.success(request, f"Módulo {module.name} {state_label} com sucesso.")
        return redirect("modules:list")


class ModuleDeleteView(CommonDeleteView):
    model = Module
    title = "Excluir Módulo"
    active_menu = "modules"
    success_url = reverse_lazy("modules:list")
    return_url = reverse_lazy("modules:list")
