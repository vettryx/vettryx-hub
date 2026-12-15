"""
==============================================================================
Módulo: Visualizações do Portal do Cliente e Gestão Staff (Portal Views)
Caminho: apps/portal/views.py
==============================================================================

Fornece isolamento rigoroso multi-tenant (`PortalClientRequiredMixin`),
prevenção contra IDOR, RBAC (`owner` vs `member`), vitrine de expansão e
gestão de acessos do portal pela equipe staff.
"""

import uuid

from clients.models import Client
from common.views import StaffRequiredMixin
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView, FormView, TemplateView
from licenses.models import License
from modules.models import Module
from releases.models import Release, parse_semver
from security.services import issue_account_invite, issue_temporary_password
from two_factor.utils import default_device

from portal.forms import ClientPortalUserCreateForm
from portal.models import ClientUser

User = get_user_model()


def _get_latest_published_versions_by_module() -> dict[int, str]:
    """
    Mapeia `{module_id: maior_versao_semver}` entre todas as releases estáveis
    publicadas e ativas (uma única consulta, sem N+1).
    """
    latest_by_module: dict[int, tuple[tuple, str]] = {}
    published_releases = Release.objects.filter(
        is_published=True,
        idle=False,
        channel=Release.Channel.STABLE,
    ).only("module_id", "version")

    for rel in published_releases:
        try:
            parsed = parse_semver(rel.version)
        except ValueError:
            continue
        current = latest_by_module.get(rel.module_id)
        if current is None or parsed > current[0]:
            latest_by_module[rel.module_id] = (parsed, rel.version)

    return {module_id: pair[1] for module_id, pair in latest_by_module.items()}


def _is_update_available(installed_version: str, latest_version: str | None) -> bool:
    """Compara `installed_version` e `latest_version` via SemVer de forma segura."""
    if not latest_version or not installed_version:
        return False
    try:
        return parse_semver(latest_version) > parse_semver(installed_version)
    except ValueError:
        return False


class PortalClientRequiredMixin(LoginRequiredMixin):
    """
    Garante que apenas usuários com vínculo ativo (`ClientUser` + `Client` ativos)
    acessem `/portal/`. Staff sem perfil de cliente é redirecionado para `/`.
    """

    portal_profile: ClientUser
    portal_client: Client

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        profile = (
            ClientUser.objects.select_related("client")
            .filter(user=request.user)
            .first()
        )
        if profile is None:
            if request.user.is_staff:
                return redirect("common:dashboard")
            return HttpResponseForbidden(
                "Sua conta não possui vínculo com o Portal do Cliente."
            )

        if not profile.is_access_active:
            return HttpResponseForbidden(
                "Seu acesso ao Portal do Cliente está inativo ou suspenso."
            )

        self.portal_profile = profile
        self.portal_client = profile.client
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["portal_profile"] = self.portal_profile
        context["portal_client"] = self.portal_client
        return context


class PortalDashboardView(PortalClientRequiredMixin, TemplateView):
    """Dashboard isolado do Cliente (`/portal/`)."""

    template_name = "portal/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        latest_versions = _get_latest_published_versions_by_module()

        licenses = list(
            License.objects.filter(client=self.portal_client, idle=False)
            .select_related("client", "core_module", "core_module__platform")
            .prefetch_related("permissions__module__platform", "permissions__module__module_type")
            .order_by("site_url")
        )

        active_licenses_count = 0
        online_instances_count = 0
        contracted_module_ids: set[int] = set()
        updates_available_count = 0

        for lic in licenses:
            if lic.status == "active":
                active_licenses_count += 1
            if lic.connection_status == "online":
                online_instances_count += 1

            for perm in lic.permissions.all():
                if perm.is_enabled and not perm.idle and not perm.module.idle:
                    contracted_module_ids.add(perm.module_id)
                    if _is_update_available(
                        lic.installed_version,
                        latest_versions.get(perm.module_id),
                    ):
                        updates_available_count += 1

        context.update(
            {
                "title": "Minhas Licenças",
                "active_portal_menu": "dashboard",
                "licenses": licenses,
                "kpis": {
                    "active_licenses": active_licenses_count,
                    "online_instances": online_instances_count,
                    "contracted_modules": len(contracted_module_ids),
                    "updates_available": updates_available_count,
                },
            }
        )
        return context


class PortalLicenseDetailView(PortalClientRequiredMixin, DetailView):
    """Detalhe de licença do próprio cliente (`/portal/licenses/<uuid>/`) com proteção Anti-IDOR."""

    model = License
    template_name = "portal/license_detail.html"

    def get_queryset(self):
        return (
            License.objects.filter(client=self.portal_client, idle=False)
            .select_related("client", "core_module", "core_module__platform")
            .prefetch_related("permissions__module__platform", "permissions__module__module_type")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        license_obj = self.object
        latest_versions = _get_latest_published_versions_by_module()

        enabled_module_ids: set[int] = set()
        contracted_modules = []
        for perm in license_obj.permissions.all():
            if perm.is_enabled and not perm.idle and not perm.module.idle:
                enabled_module_ids.add(perm.module_id)
                latest_version = latest_versions.get(perm.module_id)
                contracted_modules.append(
                    {
                        "module": perm.module,
                        "latest_version": latest_version,
                        "update_available": _is_update_available(
                            license_obj.installed_version,
                            latest_version,
                        ),
                    }
                )

        if license_obj.core_module_id:
            expansion_modules = (
                Module.objects.filter(
                    idle=False,
                    parent_core_id=license_obj.core_module_id,
                )
                .exclude(pk__in=enabled_module_ids)
                .select_related("platform", "module_type", "parent_core")
                .order_by("name")
            )
        else:
            expansion_modules = (
                Module.objects.filter(idle=False)
                .exclude(pk__in=enabled_module_ids)
                .select_related("platform", "module_type")
                .order_by("platform__name", "name")
            )

        hub_base_url = self.request.build_absolute_uri("/").rstrip("/")
        first_slug = (
            license_obj.core_module.slug
            if license_obj.core_module_id
            else (
                contracted_modules[0]["module"].slug
                if contracted_modules
                else "vettryx-os-core"
            )
        )

        context.update(
            {
                "title": license_obj.site_url,
                "active_portal_menu": "dashboard",
                "is_owner": self.portal_profile.role == ClientUser.Role.OWNER,
                "contracted_modules": contracted_modules,
                "expansion_modules": expansion_modules,
                "wp_snippet": (
                    f"define('VETTRYX_HUB_URL', '{hub_base_url}');\n"
                    f"define('VETTRYX_LICENSE_KEY', '{license_obj.api_key}');"
                ),
                "os_snippet": (
                    f"VETTRYX_HUB_URL={hub_base_url}\n"
                    f"VETTRYX_LICENSE_KEY={license_obj.api_key}\n"
                    f"VETTRYX_MODULE_SLUG={first_slug}"
                ),
            }
        )
        return context


class PortalLicenseRotateKeyView(PortalClientRequiredMixin, View):
    """Permite apenas ao `owner` rotacionar a `api_key` de uma licença do próprio cliente."""

    def post(self, request, pk, *args, **kwargs):
        if self.portal_profile.role != ClientUser.Role.OWNER:
            return HttpResponseForbidden(
                "Apenas usuários com papel Proprietário podem rotacionar a chave de API."
            )

        license_obj = get_object_or_404(
            License,
            pk=pk,
            client=self.portal_client,
            idle=False,
        )
        license_obj.api_key = uuid.uuid4()
        license_obj.save(update_fields=["api_key"])
        messages.success(
            request,
            "Nova chave de API gerada com sucesso. Atualize sua aplicação com a nova chave.",
        )
        return redirect("portal:license_detail", pk=license_obj.pk)


class PortalAccountView(PortalClientRequiredMixin, TemplateView):
    """Dados cadastrais do cliente (somente leitura) e status 2FA (`/portal/account/`)."""

    template_name = "portal/account.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "title": "Minha Conta & Segurança",
                "active_portal_menu": "account",
                "contacts": self.portal_client.contacts.select_related("contact_type").all(),
                "has_2fa": default_device(self.request.user) is not None,
            }
        )
        return context


# ==============================================================================
# GESTÃO DE ACESSOS DO PORTAL PELA EQUIPE STAFF (/clients/<pk>/portal-users/...)
# ==============================================================================


class ClientPortalUserCreateView(StaffRequiredMixin, FormView):
    """Cria um usuário não-staff (`is_staff=False`) vinculado ao cliente no Portal."""

    form_class = ClientPortalUserCreateForm
    template_name = "clients/portal_user_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.target_client = get_object_or_404(Client, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "title": f"Novo Acesso ao Portal — {self.target_client.name}",
                "active_menu": "clients",
                "target_client": self.target_client,
                "return_url": reverse("clients:detail", args=[self.target_client.pk]),
            }
        )
        return context

    def form_valid(self, form):
        mode = form.cleaned_data["activation_mode"]

        with transaction.atomic():
            user = User.objects.create_user(
                username=form.cleaned_data["username"],
                email=form.cleaned_data["email"].strip().lower(),
                first_name=(form.cleaned_data.get("first_name") or "").strip(),
                is_staff=False,
                is_superuser=False,
                is_active=True,
            )
            ClientUser.objects.create(
                user=user,
                client=self.target_client,
                role=form.cleaned_data["role"],
            )

            if mode == "temp_password":
                temp_password, _ = issue_temporary_password(
                    user,
                    request=self.request,
                    actor=self.request.user,
                )
                self.request.session["portal_onboarding_flash"] = {
                    "mode": "temp_password",
                    "username": user.username,
                    "value": temp_password,
                }
                messages.success(
                    self.request,
                    f"Acesso ao portal criado para '{user.username}' com senha temporária PCI DSS (troca obrigatória no 1º login).",
                )
            else:
                activation_url, _ = issue_account_invite(
                    user,
                    request=self.request,
                    actor=self.request.user,
                )
                self.request.session["portal_onboarding_flash"] = {
                    "mode": "invite_link",
                    "username": user.username,
                    "value": activation_url,
                }
                messages.success(
                    self.request,
                    f"Acesso ao portal criado para '{user.username}'! Link de ativação Zero-Knowledge (24h) gerado.",
                )

        return redirect("clients:detail", pk=self.target_client.pk)


class ClientPortalUserToggleIdleView(StaffRequiredMixin, View):
    """Ativa ou inativa (`idle`) um acesso existente do cliente ao Portal."""

    def post(self, request, pk, access_pk, *args, **kwargs):
        access = get_object_or_404(
            ClientUser.objects.select_related("user"),
            pk=access_pk,
            client_id=pk,
        )
        access.idle = not access.idle
        access.save(update_fields=["idle"])
        status_label = "inativado" if access.idle else "reativado"
        messages.success(
            request,
            f"Acesso de '{access.user.username}' {status_label} com sucesso.",
        )
        return redirect("clients:detail", pk=pk)
