"""
==============================================================================
Módulo: Roteamento Principal (Root URLs)
Caminho: vettryx_hub/urls.py
==============================================================================

Define as rotas web próprias, autenticação, painel administrativo e API RESTful
do VETTRYX Hub.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

# --- CUSTOMIZAÇÃO GLOBAL DO PAINEL ADMIN ---
admin.site.site_header = "VETTRYX Hub"
admin.site.site_title = "Admin VETTRYX"
admin.site.index_title = "Painel de Gestão Integrada"

urlpatterns = [
    # Instalador Gráfico (Zero-Terminal Setup Wizard)
    path("setup/", include("installer.urls")),
    # Autenticação Web
    path(
        "login/",
        auth_views.LoginView.as_view(redirect_authenticated_user=True),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # Painel Administrativo do Django
    path("admin/", admin.site.urls),
    # --- Roteamento da API RESTful ---
    path("api/v1/licenses/", include("licenses.api_urls")),
    path("api/v1/telemetry/", include("telemetry.api_urls")),
    path("api/v1/releases/", include("releases.api_urls")),
    # --- Roteamento Web Próprio (White-Label UI) ---
    path("", include("common.urls")),
    path("clients/", include("clients.urls")),
    path("modules/", include("modules.urls")),
    path("licenses/", include("licenses.urls")),
    path("telemetry/", include("telemetry.urls")),
    path("releases/", include("releases.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
