"""
==============================================================================
Módulo: Roteamento Web de Telemetria (Telemetry Web URLs)
Caminho: apps/telemetry/urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "telemetry_web"

urlpatterns = [
    path("", views.TelemetryLogListView.as_view(), name="list"),
]
