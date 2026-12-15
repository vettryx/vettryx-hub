"""
==============================================================================
Módulo: Middleware de Troca Obrigatória de Senha (ForcePasswordChangeMiddleware)
Caminho: apps/common/middleware.py
==============================================================================
"""

from django.conf import settings
from django.contrib import messages
from django.db import OperationalError, ProgrammingError
from django.shortcuts import redirect
from django.urls import reverse

ALLOWED_EXACT_PATHS = (
    "/account/password/change/",
    "/account/password/change/done/",
    "/logout/",
    "/theme.css",
    "/favicon.ico",
)


class ForcePasswordChangeMiddleware:
    """
    Bloqueia o acesso às rotas do painel quando o usuário autenticado possui
    `security_state.must_change_password=True`, redirecionando para
    `/account/password/change/` até que defina uma nova senha pessoal.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return self.get_response(request)

        path = request.path_info or request.path
        static_prefix = (
            settings.STATIC_URL if settings.STATIC_URL.startswith("/") else f"/{settings.STATIC_URL}"
        )
        if path in ALLOWED_EXACT_PATHS or path.startswith(("/static/", static_prefix)):
            return self.get_response(request)

        must_change = False
        try:
            security_state = getattr(user, "security_state", None)
            must_change = bool(security_state and security_state.must_change_password)
        except (OperationalError, ProgrammingError):
            must_change = False

        if must_change:
            messages.warning(
                request,
                "Por segurança, você precisa definir uma nova senha pessoal antes de continuar.",
                fail_silently=True,
            )
            return redirect(reverse("security:password_change"))

        return self.get_response(request)
