"""
==============================================================================
Módulo: Visualizações e API de Telemetria (Telemetry Views)
Caminho: apps/telemetry/views.py
==============================================================================

Contém o endpoint REST `/api/v1/telemetry/logs/` e a listagem web somente
leitura de eventos de telemetria com filtros e inspeção de payload JSON.
"""

import json

from common.throttling import TelemetryAPIRateThrottle
from common.views import CommonListView
from licenses.models import License
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from telemetry.models import TelemetryLog

from .serializers import TelemetryLogSerializer


class TelemetryLogCreateAPIView(APIView):
    """
    Endpoint: POST /api/v1/telemetry/logs/ (Issue #9)
    Recebe logs e erros dos sites clientes e salva no banco de dados.
    A autenticação Bearer (Licença) é garantida globalmente.
    """

    throttle_classes = [TelemetryAPIRateThrottle]

    def post(self, request, *args, **kwargs):
        serializer = TelemetryLogSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save(license=request.auth)
            return Response(
                {"status": "success", "message": "Log registrado com sucesso."},
                status=status.HTTP_201_CREATED,
            )

        return Response(
            {"status": "error", "details": serializer.errors},
            status=status.HTTP_400_BAD_REQUEST,
        )


class TelemetryLogListView(CommonListView):
    """Listagem web somente leitura de logs de telemetria com filtros e HTMX."""

    model = TelemetryLog
    template_name = "telemetry/list.html"
    partial_template_name = "telemetry/partials/table.html"
    title = "Telemetria & Logs"
    active_menu = "telemetry"
    allowed_ordering = ("created_at", "level", "module_slug", "license__site_url")
    default_ordering = "-created_at"
    search_config = [
        {
            "name": "q",
            "type": "text",
            "label": "Buscar",
            "fields": ["message", "module_slug", "license__site_url"],
        },
        {"name": "level", "type": "select", "label": "Nível"},
        {"name": "license", "type": "select", "label": "Licença"},
        {"name": "module_slug", "type": "text", "label": "Módulo"},
    ]

    def get_queryset(self):
        return super().get_queryset().select_related("license", "license__client")

    def get_row_data(self, item):
        payload_pretty = (
            json.dumps(item.payload, indent=2, ensure_ascii=False)
            if item.payload is not None
            else "{}"
        )
        return {
            "log": item,
            "payload_pretty": payload_pretty,
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["log_levels"] = TelemetryLog.LOG_LEVELS
        context["licenses"] = License.objects.select_related("client").order_by("site_url")
        return context
