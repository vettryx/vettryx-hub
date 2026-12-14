"""
==============================================================================
Módulo: Visualizações Web de Módulos (Modules Views)
Caminho: apps/modules/views.py
==============================================================================
"""

from common.models import AuxModuleType, AuxPlatform
from common.views import (
    CommonCreateView,
    CommonDeleteView,
    CommonListView,
    CommonUpdateView,
)
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View

from modules.forms import ModuleForm
from modules.models import Module


class ModuleListView(CommonListView):
    model = Module
    template_name = "modules/list.html"
    partial_template_name = "modules/partials/table.html"
    title = "Catálogo de Módulos"
    active_menu = "modules"
    allowed_ordering = ("name", "slug", "platform__name", "module_type__name", "idle")
    default_ordering = "name"
    search_config = [
        {"name": "q", "type": "text", "label": "Buscar", "fields": ["name", "slug"]},
        {"name": "platform", "type": "select", "label": "Plataforma"},
        {"name": "module_type", "type": "select", "label": "Tipo"},
        {"name": "idle", "type": "boolean", "label": "Status"},
    ]

    def get_queryset(self):
        return super().get_queryset().select_related("platform", "module_type")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["platforms"] = AuxPlatform.objects.filter(idle=False).order_by("name")
        context["module_types"] = AuxModuleType.objects.filter(idle=False).order_by("name")
        return context


class ModuleCreateView(CommonCreateView):
    model = Module
    form_class = ModuleForm
    template_name = "modules/form.html"
    title = "Novo Módulo"
    active_menu = "modules"
    return_url = reverse_lazy("modules:list")
    success_url = reverse_lazy("modules:list")


class ModuleUpdateView(CommonUpdateView):
    model = Module
    form_class = ModuleForm
    template_name = "modules/form.html"
    title = "Editar Módulo"
    active_menu = "modules"
    return_url = reverse_lazy("modules:list")
    success_url = reverse_lazy("modules:list")


class ModuleToggleIdleView(LoginRequiredMixin, View):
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
