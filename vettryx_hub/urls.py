"""
==============================================================================
Módulo: Roteamento Principal (Root URLs)
Caminho: vettryx_hub/urls.py
==============================================================================

Define as rotas web próprias, autenticação 2FA, instalador gráfico, painel
administrativo e API RESTful do VETTRYX Hub.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import RedirectView
from security.views import HubSecurityProfileView
from two_factor.urls import urlpatterns as tf_urls

# --- CUSTOMIZAÇÃO GLOBAL DO PAINEL ADMIN ---
admin.site.site_header = "VETTRYX Hub"
admin.site.site_title = "Admin VETTRYX"
admin.site.index_title = "Painel de Gestão Integrada"

urlpatterns = [
    # Instalador Gráfico (Zero-Terminal Setup Wizard)
    path("setup/", include("installer.urls")),
    # Segurança Avançada (Passkeys/WebAuthn, Reset de Senha Blindado e Recuperação com Quarentena)
    path("account/", include("security.urls")),
    path("account/two_factor/", HubSecurityProfileView.as_view()),
    # Autenticação Web com 2FA (django-two-factor-auth)
    path("", include(tf_urls)),
    path(
        "login/",
        RedirectView.as_view(pattern_name="two_factor:login", query_string=True),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # Painel Administrativo do Django
    path("admin/", admin.site.urls),
    # --- Roteamento da API RESTful ---
    path("api/v1/licenses/", include("licenses.api_urls")),
    path("api/v1/telemetry/", include("telemetry.api_urls")),
    path("api/v1/releases/", include("releases.api_urls")),
    path("api/v1/modules/", include("modules.api_urls")),
    # --- Roteamento Web Próprio (White-Label UI — vettryx-ui-core) ---
    path("", include("vettryx_ui_core.urls")),
    path("", include("common.urls")),
    path("users/", include("security.users_urls")),
    path("portal/", include("portal.urls")),
    path("clients/", include("clients.urls")),
    path("modules/", include("modules.urls")),
    path("licenses/", include("licenses.urls")),
    path("telemetry/", include("telemetry.urls")),
    path("releases/", include("releases.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
