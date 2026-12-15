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
    StaffRequiredMixin,
)
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from modules.models import Module
from rest_framework import status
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
        license_obj.last_seen_at = timezone.now()
        license_obj.save(update_fields=["last_seen_at"])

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

        # 2. Busca módulos DISPONÍVEIS para upsell (filtrados pelo Core Base da licença)
        if license_obj.core_module_id:
            active_modules = Module.objects.filter(
                idle=False,
                parent_core_id=license_obj.core_module_id,
            ).select_related("platform", "module_type")
        else:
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

        # 3. Monta o Payload JSON refletindo o status real da licença e dados do cliente
        payload = {
            "client": {
                "uid": license_obj.client.uid_formatted,
                "name": license_obj.client.name,
            },
            "license": {
                "status": license_obj.status,
                "site_url": license_obj.site_url,
                "core_module": (
                    license_obj.core_module.slug if license_obj.core_module_id else None
                ),
                "expiration_date": license_obj.expiration_date,
            },
            "modules_enabled": modules_enabled,
            "modules_available": modules_available,
        }

        return Response(payload)


class LicenseHeartbeatAPIView(APIView):
    """
    Endpoint: POST /api/v1/licenses/heartbeat/
    Atualiza o sinal de saúde (`last_seen_at`) e metadados da instância remota.
    """

    MAX_INSTALLED_VERSION_LEN = 50
    MAX_PLATFORM_VERSION_LEN = 100
    MAX_SITE_URL_LEN = 255

    def post(self, request, *args, **kwargs):
        license_obj = request.auth
        data = request.data if isinstance(request.data, dict) else {}
        now = timezone.now()
        update_fields = ["last_seen_at"]
        license_obj.last_seen_at = now

        if "environment" in data and data["environment"] not in (None, ""):
            env = str(data["environment"]).strip().lower()
            if env not in License.Environment.values:
                allowed = ", ".join(License.Environment.values)
                return Response(
                    {"detail": f"Ambiente inválido. Utilize um de: {allowed}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            license_obj.environment = env
            update_fields.append("environment")

        if "installed_version" in data and data["installed_version"] is not None:
            license_obj.installed_version = str(data["installed_version"]).strip()[
                : self.MAX_INSTALLED_VERSION_LEN
            ]
            update_fields.append("installed_version")

        if "platform_version" in data and data["platform_version"] is not None:
            license_obj.platform_version = str(data["platform_version"]).strip()[
                : self.MAX_PLATFORM_VERSION_LEN
            ]
            update_fields.append("platform_version")

        if "site_url" in data and data["site_url"] not in (None, ""):
            candidate_url = str(data["site_url"]).strip()
            validator = URLValidator()
            try:
                validator(candidate_url)
            except ValidationError:
                return Response(
                    {"detail": "O campo 'site_url' deve conter uma URL válida."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            license_obj.site_url = candidate_url[: self.MAX_SITE_URL_LEN]
            update_fields.append("site_url")

        license_obj.save(update_fields=update_fields)

        return Response(
            {
                "status": "ok",
                "license_status": license_obj.status,
                "connection_status": license_obj.connection_status,
                "server_time": now.isoformat(),
            },
            status=status.HTTP_200_OK,
        )


class LicenseListView(CommonListView):
    model = License
    template_name = "licenses/list.html"
    partial_template_name = "licenses/partials/table.html"
    title = "Licenças"
    active_menu = "licenses"
    allowed_ordering = (
        "site_url",
        "client__name",
        "core_module__name",
        "expiration_date",
        "last_seen_at",
        "idle",
    )
    default_ordering = "-expiration_date"
    search_config = [
        {
            "name": "q",
            "type": "text",
            "label": "Buscar",
            "fields": ["site_url", "client__name", "api_key", "core_module__name"],
        },
        {"name": "client", "type": "select", "label": "Cliente"},
    ]

    def get_queryset(self):
        queryset = super().get_queryset().select_related(
            "client",
            "core_module",
            "core_module__platform",
        )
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
        return License.objects.select_related(
            "client",
            "core_module",
            "core_module__platform",
            "core_module__module_type",
        ).prefetch_related(
            "permissions__module__platform",
            "permissions__module__module_type",
            "permissions__module__parent_core",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        license_obj = self.object
        permissions_by_module = {
            perm.module_id: perm for perm in license_obj.permissions.all()
        }

        if license_obj.core_module_id:
            child_addons = list(
                Module.objects.filter(
                    idle=False,
                    parent_core_id=license_obj.core_module_id,
                )
                .select_related("platform", "module_type", "parent_core")
                .order_by("name")
            )
            active_modules = (
                [license_obj.core_module, *child_addons]
                if not license_obj.core_module.idle
                else child_addons
            )
        else:
            active_modules = list(
                Module.objects.filter(idle=False)
                .select_related("platform", "module_type", "parent_core")
                .order_by("platform__name", "name")
            )

        context["module_rows"] = [
            {
                "module": mod,
                "is_core": mod.pk == license_obj.core_module_id or mod.is_core,
                "is_enabled": bool(
                    (perm := permissions_by_module.get(mod.pk))
                    and perm.is_enabled
                    and not perm.idle
                ),
            }
            for mod in active_modules
        ]

        hub_base_url = self.request.build_absolute_uri("/").rstrip("/")
        first_enabled_slug = (
            license_obj.core_module.slug
            if license_obj.core_module_id
            else next(
                (row["module"].slug for row in context["module_rows"] if row["is_enabled"]),
                "vettryx-os-core",
            )
        )
        context["hub_base_url"] = hub_base_url
        context["wp_snippet"] = (
            f"define('VETTRYX_HUB_URL', '{hub_base_url}');\n"
            f"define('VETTRYX_LICENSE_KEY', '{license_obj.api_key}');"
        )
        context["django_snippet"] = (
            f"VETTRYX_HUB_URL={hub_base_url}\n"
            f"VETTRYX_LICENSE_KEY={license_obj.api_key}\n"
            f"VETTRYX_MODULE_SLUG={first_enabled_slug}"
        )
        return context


class LicenseAddonsContextMixin:
    """Expõe lista estruturada de addons agrupáveis por `parent_core_id` no form de licença."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = context["form"]
        selected_raw = form["addons"].value() or []
        selected_ids = {str(val) for val in selected_raw}
        context["addon_items"] = [
            {
                "module": addon,
                "checked": str(addon.pk) in selected_ids,
            }
            for addon in form.fields["addons"].queryset
        ]
        return context


class LicenseCreateView(LicenseAddonsContextMixin, CommonCreateView):
    model = License
    form_class = LicenseForm
    template_name = "licenses/form.html"
    title = "Nova Licença"
    active_menu = "licenses"
    return_url = reverse_lazy("licenses_web:list")

    def get_success_url(self):
        return reverse("licenses_web:detail", kwargs={"pk": self.object.pk})


class LicenseUpdateView(LicenseAddonsContextMixin, CommonUpdateView):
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


class LicenseRotateKeyView(StaffRequiredMixin, View):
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


class LicenseToggleModuleView(StaffRequiredMixin, View):
    """Habilita ou desabilita um módulo (LicenseModulePermission) para a licença."""

    def post(self, request, pk, module_id, *args, **kwargs):
        license_obj = get_object_or_404(License.objects.select_related("core_module"), pk=pk)
        module = get_object_or_404(
            Module.objects.select_related("platform", "module_type", "parent_core"),
            pk=module_id,
            idle=False,
        )

        permission = LicenseModulePermission.objects.filter(
            license=license_obj,
            module=module,
        ).first()

        try:
            if permission is None:
                permission = LicenseModulePermission.objects.create(
                    license=license_obj,
                    module=module,
                    is_enabled=True,
                    idle=False,
                )
            else:
                permission.is_enabled = not permission.is_enabled
                permission.idle = False
                permission.save(update_fields=["is_enabled", "idle"])
        except ValidationError as exc:
            error_msg = "; ".join(exc.messages)
            messages.error(request, error_msg)
            return redirect("licenses_web:detail", pk=license_obj.pk)

        action_label = "habilitado" if permission.is_enabled else "desabilitado"
        messages.success(
            request,
            f"Módulo '{module.name}' {action_label} para {license_obj.site_url}.",
        )
        return redirect("licenses_web:detail", pk=license_obj.pk)
