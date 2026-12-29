"""
==============================================================================
Módulo: Visualizações Web e API de Módulos (Modules Views)
Caminho: apps/modules/views.py
==============================================================================
"""

import json

from common.api_security import CIPublishTokenAuthentication, HasCIPublishTokenPermission
from common.models import AuxModuleType, AuxPlatform
from common.throttling import ReleasesPublishRateThrottle
from common.views import (
    CommonCreateView,
    CommonDeleteView,
    CommonDetailView,
    CommonListView,
    CommonUpdateView,
    StaffRequiredMixin,
)
from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from licenses.models import LicenseModulePermission
from releases.models import parse_semver
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.forms import ModuleForm
from modules.models import Module, ModuleAuditEvent
from modules.services import (
    apply_module_metadata,
    audited_dependencies,
    github_repository_url,
    inherits_github_repository,
    parse_json_payload,
    record_module_event,
    request_safe_update,
    sync_module_from_github,
    update_repository,
)

AUDIT_EVENTS_LIMIT = 100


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

    def get_paginate_by(self, queryset):
        # Um limite de linhas separaria os filhos do Core, inclusive via records_per_page.
        return None

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("platform", "module_type", "parent_core")
            .prefetch_related("depends_on", "releases", "addons")
        )

    def get_module_groups(self):
        cores = {}
        children = {}
        for module in self.object_list:
            if module.is_core:
                cores[module.pk] = module
            else:
                children.setdefault(module.parent_core_id, []).append(module)

        orphans = children.pop(None, [])
        missing = children.keys() - cores.keys()
        if missing:
            cores.update(
                Module.objects.select_related("platform", "module_type", "parent_core")
                .prefetch_related("releases", "addons")
                .in_bulk(missing)
            )

        ordering = self.get_ordering()
        groups = []
        for core in sorted(
            cores.values(),
            key=lambda item: (item.platform.name.casefold(), item.name.casefold(), item.pk),
            reverse=ordering in ("-parent_core__name", "-platform__name"),
        ):
            addons = children.get(core.pk, [])
            groups.append({
                "core": core,
                "addons": addons,
                "addon_count": len(addons),
                "total_addon_count": core.addons.count(),
                "context_only": core.pk in missing,
            })
        if orphans:
            groups.append({
                "core": None,
                "addons": orphans,
                "addon_count": len(orphans),
                "total_addon_count": len(orphans),
            })
        return groups

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["module_groups"] = self.get_module_groups()
        context["platforms"] = AuxPlatform.objects.filter(idle=False).order_by("name")
        context["module_types"] = AuxModuleType.objects.filter(idle=False).order_by("name")
        context["core_modules"] = (
            Module.objects.filter(module_type__name__istartswith="core", idle=False)
            .select_related("platform")
            .order_by("platform__name", "name")
        )
        return context


class ModuleDetailView(CommonDetailView):
    """Overview técnico completo do módulo: grafo, stack/bibliotecas e histórico de releases."""

    model = Module
    template_name = "modules/detail.html"
    active_menu = "modules"
    return_url = reverse_lazy("modules:list")

    def get_queryset(self):
        return Module.objects.select_related(
            "platform",
            "module_type",
            "parent_core",
            "parent_core__platform",
        ).prefetch_related(
            "depends_on__platform",
            "depends_on__module_type",
            "required_by__platform",
            "required_by__module_type",
            "addons__platform",
            "addons__module_type",
            "releases",
            "audit_events",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        mod: Module = self.object
        own_releases = list(mod.releases.annotate(download_count=Count("download_logs")))
        for rel in own_releases:
            rel.inherited_from = None

        combined_releases = list(own_releases)
        can_inherit = inherits_github_repository(mod)
        if can_inherit:
            own_versions = {rel.version for rel in own_releases}
            parent_releases = (
                mod.parent_core.releases.filter(is_published=True, idle=False)
                .annotate(download_count=Count("download_logs"))
            )
            for p_rel in parent_releases:
                if p_rel.version not in own_versions:
                    p_rel.inherited_from = mod.parent_core
                    combined_releases.append(p_rel)

        ordered_releases = sorted(
            combined_releases,
            key=lambda rel: parse_semver(rel.version),
            reverse=True,
        )
        latest_rel = mod.latest_release
        latest_release_inherited = False
        if latest_rel is None and can_inherit:
            latest_rel = mod.parent_core.latest_release
            latest_release_inherited = latest_rel is not None

        active_licenses_count = LicenseModulePermission.objects.filter(
            module=mod,
            is_enabled=True,
            idle=False,
            license__idle=False,
            license__client__idle=False,
        ).count()

        context.update(
            {
                "title": mod.name,
                "latest_release": latest_rel,
                "latest_release_inherited": latest_release_inherited,
                "github_parent": mod.parent_core if can_inherit else None,
                "github_url": (
                    github_repository_url(mod.parent_core) if can_inherit else mod.repository_url
                ),
                "ordered_releases": ordered_releases,
                "audit_events": list(mod.audit_events.all()[:AUDIT_EVENTS_LIMIT]),
                "dependencies_list": mod.depends_on.filter(idle=False).select_related(
                    "platform", "module_type"
                ),
                "dependents_addons": mod.addons.filter(idle=False).select_related(
                    "platform", "module_type"
                ),
                "dependents_required_by": mod.required_by.filter(idle=False).select_related(
                    "platform", "module_type"
                ),
                "tech_stack": mod.tech_stack if isinstance(mod.tech_stack, dict) else {},
                "dependencies_health": audited_dependencies(mod),
                "can_request_update": bool(update_repository(mod)),
                "outdated_count": mod.outdated_libraries_count,
                "monitored_count": mod.monitored_libraries_count,
                "active_licenses_count": active_licenses_count,
            }
        )
        return context


class ModuleSafeUpdateView(StaffRequiredMixin, View):
    def post(self, request, pk):
        module = get_object_or_404(Module, pk=pk)
        ok, message = request_safe_update(module, request.user.get_username())
        notify = messages.success if ok else messages.error
        notify(request, message)
        return redirect("modules:detail", pk=pk)


class ModuleSyncGitHubView(StaffRequiredMixin, View):
    """Sincroniza metadados e histórico completo de releases diretamente via API do GitHub."""

    def post(self, request, pk, *args, **kwargs):
        module = get_object_or_404(Module.objects.select_related("parent_core"), pk=pk)
        try:
            result = sync_module_from_github(module, actor=request.user.get_username())
        except Exception:
            messages.error(request, "Não foi possível sincronizar com o GitHub. Tente novamente.")
        else:
            notify = messages.success if result["ok"] else messages.error
            notify(request, result["message"])
        return redirect("modules:detail", pk=module.pk)


class ModuleMetadataSyncAPIView(APIView):
    """
    Endpoint CI/CD: POST /api/v1/modules/sync-metadata/
    Autenticado por `VETTRYX_CI_PUBLISH_TOKEN` (Bearer).
    Atualiza `repository_url`, `tech_stack`, `dependencies_health` e `depends_on` (slugs).
    """

    authentication_classes = [CIPublishTokenAuthentication]
    permission_classes = [HasCIPublishTokenPermission]
    throttle_classes = [ReleasesPublishRateThrottle]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    @staticmethod
    def _parse_metadata_fields(data):
        tech_stack, stack_err = parse_json_payload(data.get("tech_stack"), dict)
        if stack_err:
            return None, f"Campo 'tech_stack' inválido: {stack_err}"

        deps_health, health_err = parse_json_payload(data.get("dependencies_health"), list)
        if health_err:
            return None, f"Campo 'dependencies_health' inválido: {health_err}"

        depends_on_slugs, deps_err = parse_json_payload(data.get("depends_on"), list)
        if deps_err:
            return None, f"Campo 'depends_on' inválido: {deps_err}"

        repo_url = data.get("repository_url")
        return (
            {
                "declared_version": data.get("declared_version"),
                "repository_url": str(repo_url) if repo_url is not None else None,
                "tech_stack": tech_stack,
                "dependencies_health": deps_health,
                "depends_on_slugs": depends_on_slugs,
            },
            None,
        )

    def post(self, request, *args, **kwargs):
        data = request.data
        module_slug = str(data.get("module_slug") or "").strip().lower()
        if not module_slug:
            return Response(
                {"detail": "O campo 'module_slug' é obrigatório."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        module = Module.objects.filter(slug=module_slug, idle=False).first()
        if module is None:
            return Response(
                {"detail": f"Módulo '{module_slug}' não encontrado ou inativo."},
                status=status.HTTP_404_NOT_FOUND,
            )

        parsed, parse_err = self._parse_metadata_fields(data)
        if parse_err:
            return Response({"detail": parse_err}, status=status.HTTP_400_BAD_REQUEST)

        previous_version = module.declared_version
        _, apply_err = apply_module_metadata(module, **parsed)
        if apply_err:
            return Response({"detail": apply_err}, status=status.HTTP_400_BAD_REQUEST)

        module.refresh_from_db()
        version_change = ""
        if parsed["declared_version"] is not None and previous_version != module.declared_version:
            version_change = (
                f" | Versão declarada: {previous_version or '—'} → {module.declared_version or '—'}"
            )
        record_module_event(
            module,
            ModuleAuditEvent.EventType.METADATA_SYNC,
            title="Auditoria técnica recebida via CI/CD",
            details=(
                f"Bibliotecas monitoradas: {module.monitored_libraries_count} | "
                f"Desatualizadas: {module.outdated_libraries_count}{version_change}"
            ),
            actor="CI/CD",
        )
        return Response(
            {
                "status": "ok",
                "module_slug": module.slug,
                "repository_url": module.repository_url,
                "tech_stack": module.tech_stack,
                "dependencies_health": module.dependencies_health,
                "outdated_libraries_count": module.outdated_libraries_count,
                "depends_on": list(module.depends_on.values_list("slug", flat=True)),
                "declared_version": module.declared_version,
                "metadata_synced_at": module.metadata_synced_at,
            },
            status=status.HTTP_200_OK,
        )


class ModuleCreateView(ModuleHierarchyContextMixin, CommonCreateView):
    model = Module
    form_class = ModuleForm
    template_name = "modules/form.html"
    title = "Novo Módulo"
    active_menu = "modules"
    return_url = reverse_lazy("modules:list")
    success_url = reverse_lazy("modules:list")

    def form_valid(self, form):
        response = super().form_valid(form)
        record_module_event(
            self.object,
            ModuleAuditEvent.EventType.CREATED,
            title=f"Módulo '{self.object.name}' cadastrado",
            details=f"Plataforma: {self.object.platform.name} | Tipo: {self.object.module_type.name}",
            actor=self.request.user.get_username(),
        )
        return response


class ModuleUpdateView(ModuleHierarchyContextMixin, CommonUpdateView):
    model = Module
    form_class = ModuleForm
    template_name = "modules/form.html"
    title = "Editar Módulo"
    active_menu = "modules"
    return_url = reverse_lazy("modules:list")
    success_url = reverse_lazy("modules:list")

    def form_valid(self, form):
        previous_dep_ids = set(self.object.depends_on.values_list("pk", flat=True))
        response = super().form_valid(form)
        actor = self.request.user.get_username()
        record_module_event(
            self.object,
            ModuleAuditEvent.EventType.UPDATED,
            title=f"Módulo '{self.object.name}' atualizado",
            details=f"Plataforma: {self.object.platform.name} | Tipo: {self.object.module_type.name}",
            actor=actor,
        )
        current_dep_ids = set(self.object.depends_on.values_list("pk", flat=True))
        if current_dep_ids != previous_dep_ids:
            dep_slugs = ", ".join(self.object.depends_on.values_list("slug", flat=True)) or "Nenhuma"
            record_module_event(
                self.object,
                ModuleAuditEvent.EventType.DEPENDENCY_CHANGED,
                title="Grafo de dependências atualizado",
                details=f"Dependências atuais: {dep_slugs}",
                actor=actor,
            )
        return response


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
