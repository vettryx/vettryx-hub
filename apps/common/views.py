"""
==============================================================================
Módulo: Visualizações Base, Dashboard e Tema (Common Views)
Caminho: apps/common/views.py
==============================================================================

Contém as Class-Based Views (CBVs) genéricas do sistema com whitelist
obrigatória de ordenação e suporte nativo a HTMX/AJAX, além do Dashboard
principal e da tela de personalização White-Label (BrandTheme).
"""

import json
from datetime import date, timedelta

from clients.models import Client
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
)
from licenses.models import License
from modules.models import Module
from portal.models import ClientUser
from releases.models import Release, ReleaseDownloadLog, parse_semver
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from telemetry.models import TelemetryLog

from common.changelog_data import get_current_version, get_platform_releases
from common.color_engine import render_theme_css
from common.forms import BrandThemeForm
from common.models import AuxPlatform, BrandTheme, mark_version_as_seen

MIN_RECORDS_PER_PAGE = 5
MAX_RECORDS_PER_PAGE = 100
EXPIRING_WINDOW_DAYS = 30
RECENT_TELEMETRY_LIMIT = 10
TELEMETRY_ERROR_WINDOW_HOURS = 24
DASHBOARD_TOP_MODULES_LIMIT = 10
DASHBOARD_DOWNLOADS_DAYS = 30


class StaffRequiredMixin(LoginRequiredMixin):
    """
    Exige usuário autenticado da equipe interna (`is_staff=True`).
    Se um cliente do portal tentar acessar uma rota interna, redireciona para `/portal/`.
    Caso contrário, retorna HTTP 403 Forbidden.
    """

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        if request.user.is_staff:
            return super().dispatch(request, *args, **kwargs)

        portal_profile = (
            ClientUser.objects.select_related("client")
            .filter(user=request.user)
            .first()
        )
        if portal_profile is not None and portal_profile.is_access_active:
            return redirect("portal:dashboard")

        return HttpResponseForbidden("Acesso restrito à equipe administrativa.")


class PartialRequestMixin:
    """Detecta requisições parciais originadas por HTMX ou AJAX (XMLHttpRequest)."""

    def is_partial_request(self) -> bool:
        return (
            self.request.headers.get("HX-Request") == "true"
            or self.request.headers.get("X-Requested-With") == "XMLHttpRequest"
        )


class CommonListView(StaffRequiredMixin, PartialRequestMixin, ListView):
    """
    CBV base de listagem com busca dinâmica, ordenação segura por whitelist,
    paginação configurável e renderização parcial para HTMX / AJAX.
    """

    template_name = "includes/apps_list.html"
    partial_template_name = "includes/partial_list_results.html"
    paginate_by = 20
    title = ""
    active_menu = ""
    header_buttons = []

    # Whitelist obrigatória para ordenação via query string (?order_by=...)
    allowed_ordering: tuple[str, ...] = ()
    default_ordering: str | None = None

    # Configurações de filtros e colunas
    search_config = []
    table_headers = []

    def get_paginate_by(self, queryset):
        raw_value = self.request.GET.get("records_per_page")
        if raw_value:
            try:
                parsed = int(raw_value)
                if MIN_RECORDS_PER_PAGE <= parsed <= MAX_RECORDS_PER_PAGE:
                    return parsed
            except (TypeError, ValueError):
                pass
        return self.paginate_by

    def get_ordering(self):
        """
        Aplica whitelist estrita em `allowed_ordering`.
        Qualquer campo não autorizado (com ou sem prefixo `-`) é ignorado,
        retornando `default_ordering`.
        """
        raw_order_by = (self.request.GET.get("order_by") or "").strip()
        if not raw_order_by:
            return self.default_ordering

        descending_param = self.request.GET.get("descending", "").strip().lower()
        is_descending = raw_order_by.startswith("-") or descending_param == "true"
        field_name = raw_order_by.lstrip("-")

        allowed_fields = {field.lstrip("-") for field in self.allowed_ordering}
        if field_name not in allowed_fields:
            return self.default_ordering

        return f"-{field_name}" if is_descending else field_name

    def get_queryset(self):
        queryset = super().get_queryset()

        for config in self.search_config:
            field = config.get("name")
            ftype = config.get("type")
            value = (self.request.GET.get(field) or "").strip()

            if not value:
                continue

            if ftype == "text":
                target_fields = config.get("fields") or [field]
                query = Q()
                for target in target_fields:
                    query |= Q(**{f"{target}__icontains": value})
                queryset = queryset.filter(query)
            elif ftype == "boolean":
                if value.lower() in ("true", "1"):
                    queryset = queryset.filter(**{field: True})
                elif value.lower() in ("false", "0"):
                    queryset = queryset.filter(**{field: False})
            elif ftype == "select":
                queryset = queryset.filter(**{field: value})

        ordering = self.get_ordering()
        if ordering:
            queryset = queryset.order_by(ordering)
        return queryset

    def get_row_data(self, item):
        return item

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        prepared_search = []
        for config in self.search_config:
            c = config.copy()
            c["value"] = self.request.GET.get(config["name"], "")
            c["id"] = f"search-{config['name']}"
            if "queryset" in config:
                c["options"] = [(str(o.pk), str(o)) for o in config["queryset"]]
            prepared_search.append(c)

        query_params = self.request.GET.copy()
        query_params.pop("page", None)

        effective_ordering = self.get_ordering() or ""
        context.update(
            {
                "title": self.title,
                "active_menu": self.active_menu,
                "header_buttons": list(self.header_buttons),
                "search_fields": prepared_search,
                "headers": self.table_headers,
                "rows": [self.get_row_data(item) for item in context["object_list"]],
                "query_params": query_params.urlencode(),
                "current_ordering": effective_ordering,
                "current_order_field": effective_ordering.lstrip("-"),
                "current_order_desc": effective_ordering.startswith("-"),
                "allowed_ordering": self.allowed_ordering,
            }
        )
        return context

    def render_to_response(self, context, **response_kwargs):
        """Retorna apenas o fragmento parcial em requisições HTMX ou AJAX."""
        if self.is_partial_request():
            return self.response_class(
                request=self.request,
                template=self.partial_template_name,
                context=context,
                **response_kwargs,
            )
        return super().render_to_response(context, **response_kwargs)


class CommonFormMixin:
    """Injeta título, menu ativo e URL de retorno nos formulários web."""

    title = ""
    active_menu = ""
    return_url = ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = self.title
        context["active_menu"] = self.active_menu
        context["return_url"] = self.return_url
        return context


class CommonCreateView(StaffRequiredMixin, CommonFormMixin, CreateView):
    def form_valid(self, form):
        messages.success(self.request, "Registro criado com sucesso!")
        return super().form_valid(form)


class CommonUpdateView(StaffRequiredMixin, CommonFormMixin, UpdateView):
    def form_valid(self, form):
        messages.success(self.request, "Registro atualizado com sucesso!")
        return super().form_valid(form)


class CommonDeleteView(StaffRequiredMixin, PartialRequestMixin, DeleteView):
    """Padroniza a confirmação de exclusão estática ou via HTMX/AJAX."""

    template_name = "includes/confirm_delete.html"
    partial_template_name = "includes/confirm_delete.html"
    title = "Confirmar Exclusão"
    active_menu = ""
    return_url = None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = self.title
        context["active_menu"] = self.active_menu
        context["cancel_url"] = self.return_url or self.success_url
        context["object_name"] = str(self.object)
        return context

    def render_to_response(self, context, **response_kwargs):
        if self.is_partial_request():
            return self.response_class(
                request=self.request,
                template=self.partial_template_name,
                context=context,
                **response_kwargs,
            )
        return super().render_to_response(context, **response_kwargs)

    def form_valid(self, form):
        messages.success(self.request, "Registro excluído com sucesso!")
        return super().form_valid(form)


class CommonTemplateView(StaffRequiredMixin, TemplateView):
    """Páginas estáticas ou dashboards autenticados."""

    title = ""
    active_menu = ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = self.title
        context["active_menu"] = self.active_menu
        return context


class CommonDetailView(StaffRequiredMixin, DetailView):
    """Base de visualização de detalhes autenticada."""

    title = ""
    active_menu = ""
    return_url = ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = self.title or str(self.object)
        context["active_menu"] = self.active_menu
        context["return_url"] = self.return_url
        return context


class DashboardView(CommonTemplateView):
    """Dashboard principal do VETTRYX Hub com KPIs reais e telemetria recente."""

    template_name = "common/dashboard.html"
    title = "Dashboard"
    active_menu = "dashboard"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        now = timezone.now()
        expiring_limit = now + timedelta(days=EXPIRING_WINDOW_DAYS)
        errors_since = now - timedelta(hours=TELEMETRY_ERROR_WINDOW_HOURS)

        active_licenses_qs = License.objects.filter(
            idle=False,
            client__idle=False,
        ).filter(Q(expiration_date__isnull=True) | Q(expiration_date__gte=now))

        expiring_licenses_count = License.objects.filter(
            idle=False,
            client__idle=False,
            expiration_date__gte=now,
            expiration_date__lte=expiring_limit,
        ).count()

        online_instances_count = License.objects.filter(
            idle=False,
            client__idle=False,
            last_seen_at__gte=errors_since,
        ).count()

        context["kpis"] = {
            "active_clients": Client.objects.filter(idle=False).count(),
            "active_licenses": active_licenses_qs.count(),
            "online_instances": online_instances_count,
            "expiring_licenses": expiring_licenses_count,
            "active_modules": Module.objects.filter(idle=False).count(),
            "published_releases": Release.objects.filter(is_published=True, idle=False).count(),
            "telemetry_errors_24h": TelemetryLog.objects.filter(
                level="ERR",
                created_at__gte=errors_since,
            ).count(),
        }
        context["recent_logs"] = (
            TelemetryLog.objects.select_related("license", "license__client")[:RECENT_TELEMETRY_LIMIT]
        )
        return context


def _compute_fleet_health_metrics(now) -> dict[str, int]:
    """Compara a versão reportada no último heartbeat das licenças ativas com a latest_release do Core."""
    active_licenses = (
        License.objects.filter(idle=False, client__idle=False)
        .filter(Q(expiration_date__isnull=True) | Q(expiration_date__gte=now))
        .select_related("core_module")
        .prefetch_related("core_module__releases")
    )

    up_to_date = 0
    outdated = 0
    no_heartbeat = 0

    for lic in active_licenses:
        installed = (lic.installed_version or "").strip().lstrip("vV")
        if not lic.last_seen_at or not installed:
            no_heartbeat += 1
            continue

        latest_rel = lic.core_module.latest_release if lic.core_module_id else None
        if latest_rel is None:
            up_to_date += 1
            continue

        try:
            if parse_semver(installed) >= parse_semver(latest_rel.version):
                up_to_date += 1
            else:
                outdated += 1
        except ValueError:
            outdated += 1

    return {
        "up_to_date": up_to_date,
        "outdated": outdated,
        "no_heartbeat": no_heartbeat,
    }


def _compute_downloads_30d_series(now) -> dict[str, list]:
    """Série temporal diária de downloads de releases nos últimos 30 dias."""
    today = timezone.localdate(now)
    start_day = today - timedelta(days=DASHBOARD_DOWNLOADS_DAYS - 1)
    start_dt = now - timedelta(days=DASHBOARD_DOWNLOADS_DAYS)

    counts_by_day = {
        row["day"]: row["total"]
        for row in ReleaseDownloadLog.objects.filter(downloaded_at__gte=start_dt)
        .annotate(day=TruncDate("downloaded_at"))
        .values("day")
        .annotate(total=Count("id"))
    }

    labels: list[str] = []
    counts: list[int] = []
    for offset in range(DASHBOARD_DOWNLOADS_DAYS):
        day = start_day + timedelta(days=offset)
        labels.append(day.strftime("%d/%m"))
        counts.append(int(counts_by_day.get(day, 0)))

    return {"labels": labels, "counts": counts}


class DashboardMetricsAPIView(LoginRequiredMixin, View):
    """Endpoint autenticado `GET /api/dashboard/metrics/` para os gráficos analíticos do Dashboard."""

    def get(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return JsonResponse({"detail": "Acesso restrito à equipe administrativa."}, status=403)

        now = timezone.now()

        # 1. Adoção por Módulo (Top 10 licenças ativas com módulo habilitado)
        adoption_qs = (
            Module.objects.filter(idle=False)
            .annotate(
                active_count=Count(
                    "licenses_permissions",
                    filter=Q(
                        licenses_permissions__is_enabled=True,
                        licenses_permissions__idle=False,
                        licenses_permissions__license__idle=False,
                        licenses_permissions__license__client__idle=False,
                    )
                    & (
                        Q(licenses_permissions__license__expiration_date__isnull=True)
                        | Q(licenses_permissions__license__expiration_date__gte=now)
                    ),
                    distinct=True,
                )
            )
            .order_by("-active_count", "name")[:DASHBOARD_TOP_MODULES_LIMIT]
        )
        module_adoption = [
            {"label": mod.name, "slug": mod.slug, "count": mod.active_count}
            for mod in adoption_qs
        ]

        # 2. Módulos por Plataforma & Core
        platform_qs = (
            AuxPlatform.objects.filter(idle=False)
            .annotate(
                total=Count("module", filter=Q(module__idle=False), distinct=True),
                cores=Count(
                    "module",
                    filter=Q(module__idle=False, module__module_type__name__istartswith="core"),
                    distinct=True,
                ),
            )
            .order_by("-total", "name")
        )
        platform_distribution = [
            {
                "label": plat.name,
                "total": plat.total,
                "cores": plat.cores,
                "addons": max(0, plat.total - plat.cores),
            }
            for plat in platform_qs
        ]
        core_qs = (
            Module.objects.filter(idle=False, module_type__name__istartswith="core")
            .annotate(addons_count=Count("addons", filter=Q(addons__idle=False), distinct=True))
            .order_by("-addons_count", "name")
        )
        core_distribution = [
            {"label": core.name, "slug": core.slug, "addons": core.addons_count}
            for core in core_qs
        ]

        return JsonResponse(
            {
                "module_adoption": module_adoption,
                "platform_distribution": platform_distribution,
                "core_distribution": core_distribution,
                "fleet_health": _compute_fleet_health_metrics(now),
                "downloads_30d": _compute_downloads_30d_series(now),
            }
        )


class BrandThemeUpdateView(StaffRequiredMixin, UpdateView):
    """Tela própria para personalização White-Label (Design Tokens + Logos)."""

    model = BrandTheme
    form_class = BrandThemeForm
    template_name = "common/theme_settings.html"
    success_url = reverse_lazy("common:theme_settings")

    def get_object(self, queryset=None):
        theme = BrandTheme.objects.filter(is_active=True).first()
        if theme is None:
            theme = BrandTheme.objects.create()
        return theme

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = "Personalização & White-Label"
        context["active_menu"] = "theme_settings"
        raw_palette = context["form"]["palette_json"].value()
        if not raw_palette:
            raw_palette = json.dumps(
                self.object.get_effective_palette(),
                ensure_ascii=False,
            )
        context["initial_palette_json"] = raw_palette
        return context

    def form_valid(self, form):
        form.instance.is_active = True
        messages.success(self.request, "Identidade visual atualizada com sucesso!")
        return super().form_valid(form)


class BrandThemeResetView(StaffRequiredMixin, View):
    """Restaura as configurações visuais para o padrão oficial VETTRYX Tech."""

    def post(self, request, *args, **kwargs):
        theme = BrandTheme.objects.filter(is_active=True).first() or BrandTheme()
        theme.reset_to_defaults(clear_media=True)
        messages.success(request, "Tema restaurado para o padrão oficial VETTRYX Tech.")
        return redirect("common:theme_settings")


class BrandThemeAssetDeleteAPIView(LoginRequiredMixin, View):
    """
    `POST /settings/theme/assets/<asset_field>/delete/`: remove imediatamente
    Logo Escura, Logo Clara ou Favicon do tema ativo (arquivo + referência).
    """

    allowed_assets = ("logo_dark", "logo_light", "favicon")

    def post(self, request, asset_field, *args, **kwargs):
        if not request.user.is_staff:
            return JsonResponse({"detail": "Acesso restrito à equipe administrativa."}, status=403)

        if asset_field not in self.allowed_assets:
            return JsonResponse({"detail": "Campo de imagem inválido."}, status=400)

        theme = BrandTheme.objects.filter(is_active=True).first()
        if theme is not None:
            field_file = getattr(theme, asset_field)
            if field_file:
                field_file.delete(save=False)
            setattr(theme, asset_field, None)
            theme.save()

        return JsonResponse(
            {
                "status": "ok",
                "asset": asset_field,
                "message": "Imagem removida com sucesso.",
            }
        )


class PostLoginRedirectView(LoginRequiredMixin, View):
    """Roteia usuários pós-login: Staff -> Dashboard (/), Cliente -> Portal (/portal/)."""

    def get(self, request, *args, **kwargs):
        if request.user.is_staff:
            return redirect("common:dashboard")

        portal_profile = (
            ClientUser.objects.select_related("client")
            .filter(user=request.user)
            .first()
        )
        if portal_profile is not None and portal_profile.is_access_active:
            return redirect("portal:dashboard")

        return HttpResponseForbidden("Sua conta não possui acesso ativo ao painel.")


class ThemeCSSView(View):
    """
    Endpoint público `/theme.css` que serve dinamicamente os Design Tokens,
    escalas tonais estilo Office e classes `.bg-brand-c{idx}` do BrandTheme ativo.
    """

    def get(self, request, *args, **kwargs):
        theme = BrandTheme.get_active()
        css_content = render_theme_css(theme.get_effective_palette())
        response = HttpResponse(css_content, content_type="text/css; charset=utf-8")
        response["Cache-Control"] = "no-cache"
        return response


class ThemePaletteAPIView(APIView):
    """
    Endpoint público `GET /api/v1/theme/` retornando a paleta dinâmica, suas
    5 variações tonais por cor e os tokens semânticos para consumo por
    front-ends e instâncias VETTRYX OS.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def get(self, request, *args, **kwargs):
        theme = BrandTheme.get_active()
        tokens = theme.get_theme_tokens()
        return Response(
            {
                "brand_name": theme.brand_name,
                "default_mode": theme.default_mode,
                "palette": tokens["palette"],
                "semantic_tokens": tokens["semantic_tokens"],
                "semantic_scales": tokens["semantic_scales"],
            }
        )


class ChangelogListView(LoginRequiredMixin, TemplateView):
    """
    Página `/changelog/` exibindo o histórico completo de versões da plataforma.
    Marca automaticamente a versão atual como lida ao ser acessada.
    """

    template_name = "common/changelog.html"

    def get(self, request, *args, **kwargs):
        mark_version_as_seen(request.user)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        releases = get_platform_releases()
        for rel in releases:
            try:
                rel["released_at_date"] = date.fromisoformat(rel["released_at"])
            except ValueError:
                rel["released_at_date"] = None

        current_version = get_current_version()
        platform_channel = releases[0]["channel"] if releases else "pre-release"

        base_template = "base.html"
        if not self.request.user.is_staff:
            portal_profile = (
                ClientUser.objects.select_related("client")
                .filter(user=self.request.user, idle=False, client__idle=False)
                .first()
            )
            if portal_profile is not None:
                base_template = "portal/base_portal.html"
                context["portal_profile"] = portal_profile
                context["portal_client"] = portal_profile.client

        context.update(
            {
                "title": "Novidades",
                "active_menu": "changelog",
                "base_template": base_template,
                "releases": releases,
                "current_version": current_version,
                "platform_channel": platform_channel,
                "has_unseen_release": False,
                "show_whats_new_modal": False,
            }
        )
        return context


class ChangelogAckAPIView(LoginRequiredMixin, View):
    """Endpoint `POST /changelog/ack/` que confirma leitura da versão corrente."""

    def post(self, request, *args, **kwargs):
        state = mark_version_as_seen(request.user)
        return JsonResponse({"status": "ok", "version": state.last_seen_version})
