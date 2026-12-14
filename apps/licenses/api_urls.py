"""
==============================================================================
Módulo: Roteamento da API de Licenças (Licenses API URLs)
Caminho: apps/licenses/api_urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "licenses"

urlpatterns = [
    path("sync/", views.LicenseSyncAPIView.as_view(), name="api_sync"),
    path("heartbeat/", views.LicenseHeartbeatAPIView.as_view(), name="api_heartbeat"),
]
