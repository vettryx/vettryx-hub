"""
==============================================================================
Módulo: Views do Instalador Gráfico (Installer Views)
Caminho: apps/installer/views.py
==============================================================================

Fluxo guiado em 4 passos (`/setup/`) armazenando progresso em sessão:
  1. Verificação de Ambiente (`/setup/`)
  2. Banco de Dados (`/setup/database/` + `POST /setup/database/test/`)
  3. Identidade Visual & Hosts (`/setup/branding/`)
  4. Conta Administrador & Provisionamento (`/setup/admin/`)
"""

import json

from common.models import DEFAULT_BRAND_THEME
from django.conf import settings
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views import View

from installer.forms import AdminAccountSetupForm, BrandingSetupForm, DatabaseSetupForm
from installer.services import (
    check_environment_requirements,
    provision_instance,
    test_database_connection,
)

SETUP_SESSION_KEY = "vettryx_setup_wizard"


def _get_wizard_state(request) -> dict:
    return dict(request.session.get(SETUP_SESSION_KEY) or {})


def _save_wizard_state(request, state: dict) -> None:
    request.session[SETUP_SESSION_KEY] = state
    request.session.modified = True


class SetupRequirementsView(View):
    """Passo 1 — Verificação de Ambiente (`/setup/`)."""

    template_name = "installer/step_requirements.html"

    def get(self, request, *args, **kwargs):
        env_report = check_environment_requirements()
        return render(
            request,
            self.template_name,
            {
                "step": 1,
                "title": "Passo 1 — Verificação de Ambiente",
                "checks": env_report["checks"],
                "can_proceed": env_report["can_proceed"],
            },
        )

    def post(self, request, *args, **kwargs):
        env_report = check_environment_requirements()
        if not env_report["can_proceed"]:
            messages.error(
                request,
                "Corrija os requisitos obrigatórios com erro antes de prosseguir.",
            )
            return render(
                request,
                self.template_name,
                {
                    "step": 1,
                    "title": "Passo 1 — Verificação de Ambiente",
                    "checks": env_report["checks"],
                    "can_proceed": False,
                },
                status=400,
            )

        state = _get_wizard_state(request)
        state["requirements_ok"] = True
        _save_wizard_state(request, state)
        return redirect("installer:step_database")


class SetupDatabaseView(View):
    """Passo 2 — Configuração do Banco de Dados (`/setup/database/`)."""

    template_name = "installer/step_database.html"

    def get(self, request, *args, **kwargs):
        state = _get_wizard_state(request)
        initial = state.get("database") or {
            "engine": "sqlite",
            "name": "db.sqlite3",
            "host": "127.0.0.1",
            "port": "5432",
        }
        form = DatabaseSetupForm(initial=initial)
        return render(
            request,
            self.template_name,
            {
                "step": 2,
                "title": "Passo 2 — Banco de Dados",
                "form": form,
            },
        )

    def post(self, request, *args, **kwargs):
        form = DatabaseSetupForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {
                    "step": 2,
                    "title": "Passo 2 — Banco de Dados",
                    "form": form,
                },
                status=400,
            )

        db_cfg = {
            "engine": form.cleaned_data["engine"],
            "name": form.cleaned_data["name"],
            "user": form.cleaned_data["user"],
            "password": form.cleaned_data["password"],
            "host": form.cleaned_data["host"],
            "port": form.cleaned_data["port"],
        }
        ok, message = test_database_connection(db_cfg)
        if not ok:
            form.add_error(None, message)
            return render(
                request,
                self.template_name,
                {
                    "step": 2,
                    "title": "Passo 2 — Banco de Dados",
                    "form": form,
                },
                status=400,
            )

        state = _get_wizard_state(request)
        state["database"] = db_cfg
        _save_wizard_state(request, state)
        return redirect("installer:step_branding")


class SetupDatabaseTestView(View):
    """Endpoint AJAX (`POST /setup/database/test/`) para testar conexão sem salvar."""

    def post(self, request, *args, **kwargs):
        if request.content_type and "application/json" in request.content_type:
            try:
                raw_payload = json.loads(request.body.decode("utf-8") or "{}")
            except (UnicodeDecodeError, ValueError):
                return JsonResponse(
                    {"ok": False, "message": "Payload JSON inválido."},
                    status=400,
                )
            if not isinstance(raw_payload, dict):
                return JsonResponse(
                    {"ok": False, "message": "Payload JSON deve ser um objeto."},
                    status=400,
                )
            data = raw_payload
        else:
            data = request.POST.dict()

        ok, message = test_database_connection(data)
        return JsonResponse({"ok": ok, "message": message}, status=200 if ok else 400)


class SetupBrandingView(View):
    """Passo 3 — Identidade da Instância & Branding (`/setup/branding/`)."""

    template_name = "installer/step_branding.html"

    def _default_hosts(self, request) -> str:
        current_host = (request.get_host() or "").split(":")[0].strip()
        hosts = []
        for host in (current_host, "127.0.0.1", "localhost"):
            if host and host not in hosts:
                hosts.append(host)
        return ",".join(hosts)

    def get(self, request, *args, **kwargs):
        state = _get_wizard_state(request)
        if not state.get("database"):
            return redirect("installer:step_database")

        saved_branding = dict(state.get("branding") or {})
        if isinstance(saved_branding.get("allowed_hosts"), list):
            saved_branding["allowed_hosts"] = ",".join(saved_branding["allowed_hosts"])

        initial = {
            **DEFAULT_BRAND_THEME,
            "allowed_hosts": self._default_hosts(request),
            **saved_branding,
        }
        form = BrandingSetupForm(initial=initial)
        return render(
            request,
            self.template_name,
            {
                "step": 3,
                "title": "Passo 3 — Identidade & Branding",
                "form": form,
            },
        )

    def post(self, request, *args, **kwargs):
        state = _get_wizard_state(request)
        if not state.get("database"):
            return redirect("installer:step_database")

        form = BrandingSetupForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {
                    "step": 3,
                    "title": "Passo 3 — Identidade & Branding",
                    "form": form,
                },
                status=400,
            )

        state["branding"] = {
            "brand_name": form.cleaned_data["brand_name"],
            "allowed_hosts": form.cleaned_data["allowed_hosts"],
            "default_mode": form.cleaned_data["default_mode"],
            "primary_color": form.cleaned_data["primary_color"],
            "accent_color": form.cleaned_data["accent_color"],
            "secondary_color": form.cleaned_data["secondary_color"],
            "surface_color": form.cleaned_data["surface_color"],
            "muted_color": form.cleaned_data["muted_color"],
        }
        _save_wizard_state(request, state)
        return redirect("installer:step_admin")


class SetupAdminView(View):
    """Passo 4 — Conta Administrador & Provisionamento (`/setup/admin/`)."""

    template_name = "installer/step_admin.html"

    def get(self, request, *args, **kwargs):
        state = _get_wizard_state(request)
        if not state.get("database"):
            return redirect("installer:step_database")
        if not state.get("branding"):
            return redirect("installer:step_branding")

        form = AdminAccountSetupForm()
        return render(
            request,
            self.template_name,
            {
                "step": 4,
                "title": "Passo 4 — Administrador & Instalação",
                "form": form,
                "summary_db": state["database"],
                "summary_branding": state["branding"],
            },
        )

    def post(self, request, *args, **kwargs):
        state = _get_wizard_state(request)
        if not state.get("database"):
            return redirect("installer:step_database")
        if not state.get("branding"):
            return redirect("installer:step_branding")

        form = AdminAccountSetupForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {
                    "step": 4,
                    "title": "Passo 4 — Administrador & Instalação",
                    "form": form,
                    "summary_db": state["database"],
                    "summary_branding": state["branding"],
                },
                status=400,
            )

        try:
            provision_instance(
                database_cfg=state["database"],
                branding_cfg=state["branding"],
                admin_cfg={
                    "username": form.cleaned_data["username"],
                    "email": form.cleaned_data["email"],
                    "password": form.cleaned_data["password"],
                },
            )
        except Exception as exc:
            form.add_error(None, f"Falha durante o provisionamento da instância: {exc}")
            return render(
                request,
                self.template_name,
                {
                    "step": 4,
                    "title": "Passo 4 — Administrador & Instalação",
                    "form": form,
                    "summary_db": state["database"],
                    "summary_branding": state["branding"],
                },
                status=500,
            )

        request.session.pop(SETUP_SESSION_KEY, None)
        messages.success(
            request,
            "Instalação concluída! Faça login com a conta administradora criada.",
        )
        return redirect(settings.LOGIN_URL)
