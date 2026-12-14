"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/telemetry/tests.py
==============================================================================

Suíte de testes para ingestão de logs via API RESTful (/api/v1/telemetry/logs/).
"""

from clients.models import Client
from django.urls import reverse
from licenses.models import License
from rest_framework import status
from rest_framework.test import APITestCase

from telemetry.models import TelemetryLog


class TelemetryLogCreateAPITests(APITestCase):
    """Cobre POST /api/v1/telemetry/logs/ com autenticação Bearer."""

    def setUp(self):
        self.logs_url = reverse("telemetry:api_logs_create")
        self.client_obj = Client.objects.create(name="Cliente Telemetria")
        self.license = License.objects.create(
            client=self.client_obj,
            site_url="https://telemetria.com.br",
        )

    def test_create_telemetry_log_returns_201_and_links_authenticated_license(self):
        payload = {
            "level": "ERR",
            "module_slug": "vettryx-wp-core",
            "message": "Falha ao sincronizar cache",
            "payload": {"php_version": "8.3", "line": 42},
        }
        response = self.client.post(
            self.logs_url,
            data=payload,
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], "success")
        self.assertEqual(TelemetryLog.objects.count(), 1)

        log = TelemetryLog.objects.get()
        self.assertEqual(log.license_id, self.license.pk)
        self.assertEqual(log.level, "ERR")
        self.assertEqual(log.module_slug, "vettryx-wp-core")
        self.assertEqual(log.payload, {"php_version": "8.3", "line": 42})

    def test_invalid_payload_returns_400(self):
        # Falta campo obrigatório `message` e `level` é inválido
        response = self.client.post(
            self.logs_url,
            data={"level": "FATAL"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["status"], "error")
        self.assertEqual(TelemetryLog.objects.count(), 0)

    def test_unauthenticated_request_returns_401(self):
        response = self.client.post(
            self.logs_url,
            data={"level": "INFO", "message": "Sem token"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(TelemetryLog.objects.count(), 0)
