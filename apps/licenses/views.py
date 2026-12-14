"""
==============================================================================
Módulo: Visualizações e API de Licenças (Licenses Views)
Caminho: apps/licenses/views.py
==============================================================================

Contém o endpoint REST `/api/v1/licenses/sync/` e as views web de gestão de
licenças, rotação segura de `api_key` e gerenciamento de `LicenseModulePermission`.
"""

import uuid

from clients.models import Client
from common.views import (
    CommonCreateView,
    CommonDeleteView,
    CommonDetailView,
    CommonListView,
    CommonUpdateView,
)
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from modules.models import Module
from rest_framework.response import Response
from rest_framework.views import APIView

from licenses.forms import LicenseForm
from licenses.models import License, LicenseModulePermission


class LicenseSyncAPIView(APIView):
    """
    Endpoint: GET /api/v1/licenses/sync/ (Issue #8)

    Como configuramos a segurança globalmente no settings.py, se o código
    chegar nesta função, é 100% garantido que o token Bearer é válido e
    que a licença está ativa. O objeto da licença já estará disponível
    automaticamente dentro de `request.auth`.
    """

    def get(self, request, *args, **kwargs):
        license_obj = request.auth

        # 1. Busca os módulos HABILITADOS para esta licença específica (sem N+1)
        enabled_permissions = license_obj.permissions.filter(
            is_enabled=True,
            idle=False,
            module__idle=False,
        ).select_related("module", "module__platform", "module__module_type")

        modules_enabled = [
            {
                "slug": perm.module.slug,
                "name": perm.module.name,
            }
            for perm in enabled_permissions
        ]

        # 2. Busca TODOS os módulos DISPONÍVEIS no catálogo (ativos, sem N+1)
        active_modules = Module.objects.filter(idle=False).select_related(
            "platform",
            "module_type",
        )
        modules_available = [
            {
                "slug": mod.slug,
                "name": mod.name,
                "platform": mod.platform.name,
                "type": mod.module_type.name,
            }
            for mod in active_modules
        ]

        # 3. Monta o Payload JSON refletindo o status real da licença
        payload = {
            "license": {
                "status": license_obj.status,
                "site_url": license_obj.site_url,
                "expiration_date": license_obj.expiration_date,
            },
            "modules_enabled": modules_enabled,
            "modules_available": modules_available,
        }

        return Response(payload)


class LicenseListView(CommonListView):
    model = License
    template_name = "licenses/list.html"
    partial_template_name = "licenses/partials/table.html"
    title = "Licenças"
    active_menu = "licenses"
    allowed_ordering = ("site_url", "client__name", "expiration_date", "idle")
    default_ordering = "-expiration_date"
    search_config = [
        {
            "name": "q",
            "type": "text",
            "label": "Buscar",
            "fields": ["site_url", "client__name", "api_key"],
        },
        {"name": "client", "type": "select", "label": "Cliente"},
    ]

    def get_queryset(self):
        queryset = super().get_queryset().select_related("client")
        status_filter = (self.request.GET.get("status") or "").strip().lower()
        now = timezone.now()

        if status_filter == "active":
            queryset = queryset.filter(idle=False, client__idle=False).filter(
                Q(expiration_date__isnull=True) | Q(expiration_date__gte=now)
            )
        elif status_filter == "expired":
            queryset = queryset.filter(
                idle=False,
                client__idle=False,
                expiration_date__lt=now,
            )
        elif status_filter == "inactive":
            queryset = queryset.filter(Q(idle=True) | Q(client__idle=True))

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["clients"] = Client.objects.order_by("name")
        context["selected_status"] = self.request.GET.get("status", "")
        return context


class LicenseDetailView(CommonDetailView):
    model = License
    template_name = "licenses/detail.html"
    active_menu = "licenses"
    return_url = reverse_lazy("licenses_web:list")

    def get_queryset(self):
        return License.objects.select_related("client").prefetch_related(
            "permissions__module__platform",
            "permissions__module__module_type",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        license_obj = self.object
        permissions_by_module = {
            perm.module_id: perm for perm in license_obj.permissions.all()
        }
        active_modules = (
            Module.objects.filter(idle=False)
            .select_related("platform", "module_type")
            .order_by("platform__name", "name")
        )
        context["module_rows"] = [
            {
                "module": mod,
                "is_enabled": bool(
                    (perm := permissions_by_module.get(mod.pk))
                    and perm.is_enabled
                    and not perm.idle
                ),
            }
            for mod in active_modules
        ]
        return context


class LicenseCreateView(CommonCreateView):
    model = License
    form_class = LicenseForm
    template_name = "licenses/form.html"
    title = "Nova Licença"
    active_menu = "licenses"
    return_url = reverse_lazy("licenses_web:list")

    def get_success_url(self):
        return reverse("licenses_web:detail", kwargs={"pk": self.object.pk})


class LicenseUpdateView(CommonUpdateView):
    model = License
    form_class = LicenseForm
    template_name = "licenses/form.html"
    title = "Editar Licença"
    active_menu = "licenses"
    return_url = reverse_lazy("licenses_web:list")

    def get_success_url(self):
        return reverse("licenses_web:detail", kwargs={"pk": self.object.pk})


class LicenseDeleteView(CommonDeleteView):
    model = License
    title = "Excluir Licença"
    active_menu = "licenses"
    success_url = reverse_lazy("licenses_web:list")
    return_url = reverse_lazy("licenses_web:list")


class LicenseRotateKeyView(LoginRequiredMixin, View):
    """Rotaciona a api_key da licença in-place sem alterar a PK nem perder FKs."""

    def post(self, request, pk, *args, **kwargs):
        license_obj = get_object_or_404(License, pk=pk)
        license_obj.api_key = uuid.uuid4()
        license_obj.save(update_fields=["api_key"])
        messages.success(
            request,
            "Nova chave de API gerada com sucesso. A chave anterior foi revogada imediatamente.",
        )
        return redirect("licenses_web:detail", pk=license_obj.pk)


class LicenseToggleModuleView(LoginRequiredMixin, View):
    """Habilita ou desabilita um módulo (LicenseModulePermission) para a licença."""

    def post(self, request, pk, module_id, *args, **kwargs):
        license_obj = get_object_or_404(License, pk=pk)
        module = get_object_or_404(Module, pk=module_id, idle=False)

        permission, created = LicenseModulePermission.objects.get_or_create(
            license=license_obj,
            module=module,
            defaults={"is_enabled": True, "idle": False},
        )
        if not created:
            permission.is_enabled = not permission.is_enabled
            permission.idle = False
            permission.save(update_fields=["is_enabled", "idle"])

        action_label = "habilitado" if permission.is_enabled else "desabilitado"
        messages.success(
            request,
            f"Módulo '{module.name}' {action_label} para {license_obj.site_url}.",
        )
        return redirect("licenses_web:detail", pk=license_obj.pk)
