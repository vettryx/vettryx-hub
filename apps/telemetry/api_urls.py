"""
==============================================================================
Módulo: Roteamento da API de Telemetria (Telemetry API URLs)
Caminho: apps/telemetry/api_urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "telemetry"

urlpatterns = [
    path("logs/", views.TelemetryLogCreateAPIView.as_view(), name="api_logs_create"),
]
