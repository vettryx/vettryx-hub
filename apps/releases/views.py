"""
==============================================================================
Módulo: API de Auto-Update e Views Web (Releases Views)
Caminho: apps/releases/views.py
==============================================================================

Expõe os endpoints M2M autenticados por licença (`/api/v1/releases/check/` e
`/api/v1/releases/<pk>/download/`) e a interface web de gestão de releases.
"""

import ipaddress

from common.api_security import CIPublishTokenAuthentication, HasCIPublishTokenPermission
from common.throttling import ReleasesAPIRateThrottle, ReleasesPublishRateThrottle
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
from django.db.models import Count
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from licenses.models import LicenseModulePermission
from modules.models import Module, ModuleAuditEvent
from modules.services import apply_module_metadata, parse_json_payload, record_module_event
from rest_framework import status
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from releases.forms import ReleaseForm
from releases.models import (
    Release,
    ReleaseDownloadLog,
    parse_semver,
    validate_package_extension,
)

RECENT_DOWNLOADS_LIMIT = 20
MAX_USER_AGENT_LENGTH = 255


def _license_has_module_access(license_obj, module: Module) -> bool:
    """Verifica se a licença autenticada tem permissão ativa para o módulo."""
    return LicenseModulePermission.objects.filter(
        license=license_obj,
        module=module,
        is_enabled=True,
        idle=False,
    ).exists()


def _extract_client_ip(request) -> str | None:
    """Extrai IP do cliente com suporte a X-Forwarded-For e validação de formato."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    candidate = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


# ==============================================================================
# 1. API REST M2M — AUTO-UPDATE (AUTENTICADA VIA BEARER LICENSE)
# ==============================================================================


class ReleaseCheckAPIView(APIView):
    """
    Endpoint: GET /api/v1/releases/check/
    Query params: module (obrigatório), current_version (obrigatório), channel (default: stable).
    """

    throttle_classes = [ReleasesAPIRateThrottle]

    @staticmethod
    def _validate_query_params(request):
        module_slug = (
            request.query_params.get("module", "").strip()
            or request.query_params.get("module_slug", "").strip()
        ).lower()
        current_version = (request.query_params.get("current_version") or "").strip()
        channel = (request.query_params.get("channel") or Release.Channel.STABLE).strip().lower()

        if not module_slug or not current_version:
            return None, "Os parâmetros 'module' e 'current_version' são obrigatórios."

        if channel not in Release.Channel.values:
            allowed = ", ".join(Release.Channel.values)
            return None, f"Canal inválido. Utilize um de: {allowed}."

        try:
            current_semver = parse_semver(current_version)
        except ValueError:
            return None, "Parâmetro 'current_version' não está em formato SemVer válido."

        return (module_slug, current_version, current_semver, channel), None

    def get(self, request, *args, **kwargs):
        parsed, error_detail = self._validate_query_params(request)
        if error_detail is not None:
            return Response({"detail": error_detail}, status=status.HTTP_400_BAD_REQUEST)

        module_slug, current_version, current_semver, channel = parsed

        module = Module.objects.filter(slug=module_slug, idle=False).first()
        if module is None:
            return Response(
                {"detail": "Módulo não encontrado ou inativo."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not _license_has_module_access(request.auth, module):
            return Response(
                {"detail": "Esta licença não possui permissão ativa para o módulo solicitado."},
                status=status.HTTP_403_FORBIDDEN,
            )

        published_releases = list(
            Release.objects.filter(
                module=module,
                channel=channel,
                is_published=True,
                idle=False,
            )
        )

        if not published_releases:
            payload = {
                "module": module.slug,
                "channel": channel,
                "current_version": current_version,
                "latest_version": None,
                "update_available": False,
                "is_mandatory": False,
                "min_platform_version": "",
                "changelog": "",
                "sha256": "",
                "file_size": 0,
                "published_at": None,
                "download_url": None,
            }
            return Response(payload)

        latest_release = max(published_releases, key=lambda rel: parse_semver(rel.version))
        download_path = reverse("releases:api_download", args=[latest_release.pk])
        download_url = (
            request.build_absolute_uri(download_path) if latest_release.package_file else None
        )
        return Response(
            {
                "module": module.slug,
                "channel": channel,
                "current_version": current_version,
                "latest_version": latest_release.version,
                "update_available": parse_semver(latest_release.version) > current_semver,
                "is_mandatory": latest_release.is_mandatory,
                "min_platform_version": latest_release.min_platform_version,
                "changelog": latest_release.changelog,
                "sha256": latest_release.sha256,
                "file_size": latest_release.file_size,
                "published_at": latest_release.published_at,
                "download_url": download_url,
            }
        )


class ReleaseDownloadNegotiation(DefaultContentNegotiation):
    def get_accept_list(self, request):
        # FileResponse envia o pacote diretamente. O DRF só renderiza os erros.
        accepted = super().get_accept_list(request)
        for media_type in accepted:
            if media_type.partition(";")[0].strip().lower() in (
                "application/zip",
                "application/octet-stream",
            ):
                return ["application/json"]
        return accepted


class ReleaseDownloadAPIView(APIView):
    """
    Endpoint: GET /api/v1/releases/<int:pk>/download/
    Faz streaming seguro do pacote com header X-Package-SHA256 e audita o download.
    """

    throttle_classes = [ReleasesAPIRateThrottle]
    content_negotiation_class = ReleaseDownloadNegotiation

    def get(self, request, pk, *args, **kwargs):
        release = (
            Release.objects.select_related("module")
            .filter(
                pk=pk,
                is_published=True,
                idle=False,
                module__idle=False,
            )
            .first()
        )
        if release is None or not release.package_file:
            return Response(
                {"detail": "Release não encontrada ou não publicada."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not _license_has_module_access(request.auth, release.module):
            return Response(
                {"detail": "Esta licença não possui permissão ativa para baixar este módulo."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not release.package_file.storage.exists(release.package_file.name):
            return Response(
                {"detail": "Arquivo do pacote indisponível no armazenamento."},
                status=status.HTTP_404_NOT_FOUND,
            )

        user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:MAX_USER_AGENT_LENGTH]
        ReleaseDownloadLog.objects.create(
            release=release,
            license=request.auth,
            ip_address=_extract_client_ip(request),
            user_agent=user_agent,
        )

        file_handle = release.package_file.open("rb")
        response = FileResponse(
            file_handle,
            as_attachment=True,
            filename=release.download_filename,
            content_type="application/zip" if release.download_filename.endswith(".zip") else None,
        )
        response["X-Package-SHA256"] = release.sha256
        return response


def _parse_bool_flag(raw_value, default: bool = False) -> bool:
    """Converte valores recebidos em form-data ('true', '1', 'yes', etc.) para bool."""
    if raw_value is None or raw_value == "":
        return default
    if isinstance(raw_value, bool):
        return raw_value
    return str(raw_value).strip().lower() in ("1", "true", "yes", "on", "sim")


class ReleasePublishAPIView(APIView):
    """
    Endpoint CI/CD: POST /api/v1/releases/publish/
    Autenticado exclusivamente por `VETTRYX_CI_PUBLISH_TOKEN` (Bearer).
    Recebe pacote em multipart/form-data, calcula SHA-256 e publica/atualiza a Release.
    """

    authentication_classes = [CIPublishTokenAuthentication]
    permission_classes = [HasCIPublishTokenPermission]
    throttle_classes = [ReleasesPublishRateThrottle]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @staticmethod
    def _validate_optional_metadata(data):
        tech_stack, stack_err = parse_json_payload(data.get("tech_stack"), dict)
        if stack_err:
            return None, f"Campo 'tech_stack' inválido: {stack_err}"

        deps_health, health_err = parse_json_payload(data.get("dependencies_health"), list)
        if health_err:
            return None, f"Campo 'dependencies_health' inválido: {health_err}"

        repo_url = data.get("repository_url")
        return (
            {
                "repository_url": str(repo_url).strip() if repo_url else None,
                "tech_stack": tech_stack,
                "dependencies_health": deps_health,
            },
            None,
        )

    @classmethod
    def _validate_payload(cls, request):
        data = request.data
        module_slug = (data.get("module_slug") or "").strip().lower()
        version = (data.get("version") or "").strip()
        channel = (data.get("channel") or Release.Channel.STABLE).strip().lower()
        package_file = request.FILES.get("package_file")

        error = None
        if not module_slug:
            error = "O campo 'module_slug' é obrigatório."
        elif not version:
            error = "O campo 'version' é obrigatório."
        elif package_file is None:
            error = "O arquivo 'package_file' é obrigatório."
        elif channel not in Release.Channel.values:
            allowed = ", ".join(Release.Channel.values)
            error = f"Canal inválido. Utilize um de: {allowed}."
        else:
            try:
                parse_semver(version)
                validate_package_extension(package_file)
            except ValueError:
                error = "O campo 'version' deve estar em formato SemVer válido (ex.: 1.2.0)."
            except ValidationError as exc:
                error = "; ".join(exc.messages)

        if error is not None:
            return None, error

        meta, meta_err = cls._validate_optional_metadata(data)
        if meta_err is not None:
            return None, meta_err

        changelog = data.get("changelog")
        if changelog is None:
            changelog = data.get("release_notes", "")

        return (
            {
                "module_slug": module_slug,
                "version": version,
                "channel": channel,
                "package_file": package_file,
                "changelog": str(changelog or ""),
                "min_platform_version": (data.get("min_platform_version") or "").strip()[:50],
                "is_active": _parse_bool_flag(data.get("is_active"), default=True),
                "is_mandatory": _parse_bool_flag(data.get("is_mandatory"), default=False),
                "overwrite": _parse_bool_flag(data.get("overwrite"), default=False),
                **meta,
            },
            None,
        )

    def post(self, request, *args, **kwargs):
        parsed, error_detail = self._validate_payload(request)
        if error_detail is not None:
            return Response({"detail": error_detail}, status=status.HTTP_400_BAD_REQUEST)

        module = Module.objects.filter(slug=parsed["module_slug"], idle=False).first()
        if module is None:
            return Response(
                {"detail": f"Módulo '{parsed['module_slug']}' não encontrado ou inativo."},
                status=status.HTTP_404_NOT_FOUND,
            )

        existing = Release.objects.filter(module=module, version=parsed["version"]).first()
        if existing is not None:
            if not parsed["overwrite"]:
                return Response(
                    {
                        "detail": (
                            f"A release '{module.slug}' v{parsed['version']} já existe. "
                            "Envie overwrite=true para substituir."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            existing.channel = parsed["channel"]
            existing.package_file = parsed["package_file"]
            if parsed["changelog"]:
                existing.changelog = parsed["changelog"]
            if parsed["min_platform_version"]:
                existing.min_platform_version = parsed["min_platform_version"]
            existing.is_published = parsed["is_active"]
            existing.is_mandatory = parsed["is_mandatory"]
            existing.idle = False
            existing.save()
            release = existing
            http_status = status.HTTP_200_OK
        else:
            release = Release.objects.create(
                module=module,
                version=parsed["version"],
                channel=parsed["channel"],
                changelog=parsed["changelog"],
                package_file=parsed["package_file"],
                min_platform_version=parsed["min_platform_version"],
                is_published=parsed["is_active"],
                is_mandatory=parsed["is_mandatory"],
                idle=False,
            )
            http_status = status.HTTP_201_CREATED

        apply_module_metadata(
            module,
            repository_url=parsed["repository_url"],
            tech_stack=parsed["tech_stack"],
            dependencies_health=parsed["dependencies_health"],
        )

        if release.is_published:
            record_module_event(
                module,
                ModuleAuditEvent.EventType.RELEASE_PUBLISHED,
                title=f"Release v{release.version} ({release.channel}) publicada via CI/CD",
                details=(
                    f"SHA-256: {release.sha256[:16]}... | "
                    f"Tamanho: {release.formatted_file_size}"
                ),
                actor="CI/CD",
            )

        return Response(
            {
                "id": release.pk,
                "module_slug": module.slug,
                "version": release.version,
                "channel": release.channel,
                "sha256": release.sha256,
                "file_size": release.file_size,
                "is_active": release.is_published and not release.idle,
                "is_published": release.is_published,
                "min_platform_version": release.min_platform_version,
                "published_at": release.published_at,
            },
            status=http_status,
        )


# ==============================================================================
# 2. INTERFACE WEB — GESTÃO DE RELEASES (/releases/)
# ==============================================================================


class ReleaseListView(CommonListView):
    model = Release
    template_name = "releases/list.html"
    partial_template_name = "releases/partials/table.html"
    title = "Central de Releases"
    active_menu = "releases"
    allowed_ordering = (
        "created_at",
        "published_at",
        "version",
        "channel",
        "module__name",
        "file_size",
        "download_count",
    )
    default_ordering = "-created_at"
    search_config = [
        {
            "name": "q",
            "type": "text",
            "label": "Buscar",
            "fields": ["version", "changelog", "module__name", "module__slug"],
        },
        {"name": "module", "type": "select", "label": "Módulo"},
        {"name": "channel", "type": "select", "label": "Canal"},
    ]

    def get_queryset(self):
        queryset = (
            super()
            .get_queryset()
            .select_related("module", "module__platform")
            .annotate(download_count=Count("download_logs"))
        )
        status_filter = (self.request.GET.get("status") or "").strip().lower()
        if status_filter == "published":
            queryset = queryset.filter(is_published=True, idle=False)
        elif status_filter == "draft":
            queryset = queryset.filter(is_published=False, idle=False)
        elif status_filter == "inactive":
            queryset = queryset.filter(idle=True)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["modules"] = Module.objects.filter(idle=False).order_by("name")
        context["channels"] = Release.Channel.choices
        context["selected_status"] = self.request.GET.get("status", "")
        return context


class ReleaseDetailView(CommonDetailView):
    model = Release
    template_name = "releases/detail.html"
    active_menu = "releases"
    return_url = reverse_lazy("releases_web:list")

    def get_queryset(self):
        return Release.objects.select_related("module", "module__platform").annotate(
            download_count=Count("download_logs")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["recent_downloads"] = (
            self.object.download_logs.select_related("license", "license__client")[
                :RECENT_DOWNLOADS_LIMIT
            ]
        )
        return context


class ReleaseCreateView(CommonCreateView):
    model = Release
    form_class = ReleaseForm
    template_name = "releases/form.html"
    title = "Nova Release"
    active_menu = "releases"
    return_url = reverse_lazy("releases_web:list")

    def get_success_url(self):
        return reverse("releases_web:detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.object.is_published:
            record_module_event(
                self.object.module,
                ModuleAuditEvent.EventType.RELEASE_PUBLISHED,
                title=f"Release v{self.object.version} ({self.object.channel}) publicada",
                details=f"Cadastrada pelo painel web ({self.object.formatted_file_size}).",
                actor=self.request.user.get_username(),
            )
        return response


class ReleaseUpdateView(CommonUpdateView):
    model = Release
    form_class = ReleaseForm
    template_name = "releases/form.html"
    title = "Editar Release"
    active_menu = "releases"
    return_url = reverse_lazy("releases_web:list")

    def get_success_url(self):
        return reverse("releases_web:detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.object.is_published:
            record_module_event(
                self.object.module,
                ModuleAuditEvent.EventType.RELEASE_PUBLISHED,
                title=f"Release v{self.object.version} ({self.object.channel}) publicada",
                details=f"Cadastrada pelo painel web ({self.object.formatted_file_size}).",
                actor=self.request.user.get_username(),
            )
        return response


class ReleaseTogglePublishView(StaffRequiredMixin, View):
    """Alterna publicação de uma release (Publicar / Despublicar)."""

    def post(self, request, pk, *args, **kwargs):
        release = get_object_or_404(Release, pk=pk)
        release.is_published = not release.is_published
        update_fields = ["is_published", "updated_at"]
        if release.is_published and release.published_at is None:
            release.published_at = timezone.now()
            update_fields.append("published_at")
        release.save(update_fields=update_fields)

        if release.is_published:
            record_module_event(
                release.module,
                ModuleAuditEvent.EventType.RELEASE_PUBLISHED,
                title=f"Release v{release.version} ({release.channel}) publicada",
                details="Publicação ativada pelo painel web.",
                actor=request.user.get_username(),
            )

        state_label = "publicada" if release.is_published else "movida para rascunho"
        messages.success(request, f"Release {release.module.slug} v{release.version} {state_label}.")
        return redirect("releases_web:detail", pk=release.pk)


class ReleaseDeleteView(CommonDeleteView):
    model = Release
    title = "Excluir Release"
    active_menu = "releases"
    success_url = reverse_lazy("releases_web:list")
    return_url = reverse_lazy("releases_web:list")
