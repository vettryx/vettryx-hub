"""
==============================================================================
Módulo: Roteamento da API de Releases (Releases API URLs)
Caminho: apps/releases/api_urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "releases"

urlpatterns = [
    path("check/", views.ReleaseCheckAPIView.as_view(), name="api_check"),
    path("publish/", views.ReleasePublishAPIView.as_view(), name="api_publish"),
    path("<int:pk>/download/", views.ReleaseDownloadAPIView.as_view(), name="api_download"),
]
