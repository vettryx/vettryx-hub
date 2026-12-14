"""
==============================================================================
Módulo: Middleware do Instalador (SetupRequiredMiddleware)
Caminho: apps/installer/middleware.py
==============================================================================

Redireciona requisições para `/setup/` enquanto a instância não estiver
instalada e bloqueia `/setup/*` com 404 após a conclusão do setup.
"""

from django.conf import settings
from django.http import HttpResponseNotFound, JsonResponse
from django.shortcuts import redirect

from installer.services import is_instance_installed

ALLOWED_UNINSTALLED_EXACT_PATHS = ("/theme.css", "/favicon.ico")


class SetupRequiredMiddleware:
    """Controla o ciclo de vida de acesso ao Setup Wizard `/setup/`."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info or request.path
        is_setup_path = path == "/setup" or path.startswith("/setup/")

        if is_instance_installed():
            if is_setup_path:
                return HttpResponseNotFound("Assistente de instalação desativado.")
            return self.get_response(request)

        # Instância ainda não instalada: libera apenas setup, static, theme.css e favicon
        static_prefix = settings.STATIC_URL if settings.STATIC_URL.startswith("/") else f"/{settings.STATIC_URL}"
        if (
            is_setup_path
            or path in ALLOWED_UNINSTALLED_EXACT_PATHS
            or path.startswith(("/static/", static_prefix))
        ):
            return self.get_response(request)

        if path.startswith("/api/"):
            return JsonResponse(
                {"detail": "Instância ainda não configurada. Conclua o assistente em /setup/."},
                status=503,
            )

        return redirect("/setup/")
