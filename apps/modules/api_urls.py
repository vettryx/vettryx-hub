"""
==============================================================================
Módulo: Roteamento da API de Módulos (Modules API URLs)
Caminho: apps/modules/api_urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "modules_api"

urlpatterns = [
    path(
        "sync-metadata/",
        views.ModuleMetadataSyncAPIView.as_view(),
        name="api_sync_metadata",
    ),
]
