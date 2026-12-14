"""
==============================================================================
Módulo: Testes Ponta a Ponta (E2E) e Segurança
Caminho: apps/common/tests_e2e.py
==============================================================================

Cobre:
  1. Instalação limpa Zero-Terminal (/setup/ -> instance.json -> login 2FA).
  2. Ciclo completo de Ecossistema & Auto-Update (sync -> heartbeat -> check -> download -> telemetry).
  3. 2FA, Headers de Segurança, CORS restrito à API e Rate Limiting (HTTP 429).
"""

import copy
import hashlib
import shutil
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

from clients.models import Client
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from installer.services import is_instance_installed, reconfigure_default_database
from licenses.models import License, LicenseModulePermission
from modules.models import Module
from releases.models import Release, ReleaseDownloadLog
from rest_framework import status
from rest_framework.test import APITestCase
from telemetry.models import TelemetryLog

from common.models import AuxModuleType, AuxPlatform, BrandTheme
from common.throttling import LicenseRateThrottle
from vettryx_hub.instance_config import load_instance_config

User = get_user_model()


class CleanInstallationE2ETests(TransactionTestCase):
    """E2E — Instalação limpa Zero-Terminal até login bem-sucedido em two_factor:login."""

    def setUp(self):
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="vettryx_e2e_install_"))
        self.config_path = self._tmp_dir / "config" / "instance.json"
        self.addCleanup(lambda: shutil.rmtree(self._tmp_dir, ignore_errors=True))

    def test_zero_terminal_setup_and_two_factor_login_e2e(self):
        original_db = copy.deepcopy(settings.DATABASES["default"])
        original_hosts = list(settings.ALLOWED_HOSTS)
        target_sqlite = self._tmp_dir / "e2e_hub.sqlite3"
        admin_secret = f"Vettryx#E2E{uuid.uuid4().hex[:8]}"

        try:
            with override_settings(
                SETUP_WIZARD_BYPASS=False,
                INSTANCE_CONFIG_PATH=self.config_path,
                SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies",
            ):
                # 1. Bloqueios antes da instalação
                self.assertFalse(is_instance_installed())
                self.assertEqual(self.client.get("/").status_code, status.HTTP_302_FOUND)
                self.assertEqual(
                    self.client.get(reverse("two_factor:login")).status_code,
                    status.HTTP_302_FOUND,
                )
                self.assertEqual(
                    self.client.get(reverse("licenses:api_sync")).status_code,
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                )

                # 2. Execução dos 4 passos do Setup Wizard
                self.assertEqual(
                    self.client.post(reverse("installer:step_requirements")).status_code,
                    status.HTTP_302_FOUND,
                )
                self.assertEqual(
                    self.client.post(
                        reverse("installer:step_database"),
                        data={"engine": "sqlite", "name": str(target_sqlite)},
                    ).status_code,
                    status.HTTP_302_FOUND,
                )
                self.assertEqual(
                    self.client.post(
                        reverse("installer:step_branding"),
                        data={
                            "brand_name": "VETTRYX E2E Hub",
                            "allowed_hosts": "testserver,127.0.0.1,localhost",
                            "default_mode": "dark",
                            "primary_color": "#023047",
                            "accent_color": "#39E74F",
                            "secondary_color": "#00C2FF",
                            "surface_color": "#F0F8FF",
                            "muted_color": "#64748B",
                        },
                    ).status_code,
                    status.HTTP_302_FOUND,
                )
                step4_resp = self.client.post(
                    reverse("installer:step_admin"),
                    data={
                        "username": "e2e_admin",
                        "email": "e2e@vettryx.com.br",
                        "password": admin_secret,
                        "password_confirm": admin_secret,
                    },
                )
                self.assertEqual(step4_resp.status_code, status.HTTP_302_FOUND)
                self.assertEqual(step4_resp["Location"], reverse("two_factor:login"))

                # 3. Confirma instance.json, BrandTheme e bloqueio posterior de /setup/
                saved_cfg = load_instance_config(self.config_path)
                self.assertTrue(saved_cfg and saved_cfg["installed"] is True)
                self.assertEqual(BrandTheme.get_active().brand_name, "VETTRYX E2E Hub")
                self.assertEqual(
                    self.client.get(reverse("installer:step_requirements")).status_code,
                    status.HTTP_404_NOT_FOUND,
                )

                # 4. Login real na tela two_factor:login com a conta criada
                login_url = reverse("two_factor:login")
                self.assertEqual(self.client.get(login_url).status_code, status.HTTP_200_OK)
                login_resp = self.client.post(
                    login_url,
                    data={
                        "login_view-current_step": "auth",
                        "auth-username": "e2e_admin",
                        "auth-password": admin_secret,
                    },
                    follow=True,
                )
                self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
                self.assertTrue(login_resp.wsgi_request.user.is_authenticated)
                self.assertEqual(login_resp.wsgi_request.user.username, "e2e_admin")
        finally:
            reconfigure_default_database(original_db)
            settings.ALLOWED_HOSTS = original_hosts


class EcosystemAndAutoUpdateE2ETests(APITestCase):
    """E2E — Ciclo completo sync -> heartbeat -> check -> download -> telemetry."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self._tmp_media = tempfile.mkdtemp(prefix="vettryx_e2e_media_")
        self._media_override = override_settings(MEDIA_ROOT=self._tmp_media)
        self._media_override.enable()
        self.addCleanup(self._cleanup_media)

        self.client_obj = Client.objects.create(name="RN Pinturas E2E")
        platform = AuxPlatform.objects.create(name="Django SaaS")
        mod_type = AuxModuleType.objects.create(name="Core")
        self.module = Module.objects.create(
            name="RN Pinturas Core",
            platform=platform,
            module_type=mod_type,
            slug="rn-pinturas-core",
        )
        self.license = License.objects.create(
            client=self.client_obj,
            site_url="https://erp.rnpinturas.com.br",
        )
        LicenseModulePermission.objects.create(
            license=self.license,
            module=self.module,
            is_enabled=True,
        )

        self.pkg_v120_bytes = b"PK\x03\x04rn-pinturas-core-1.2.0-release-payload"
        Release.objects.create(
            module=self.module,
            version="1.0.0",
            package_file=SimpleUploadedFile("rn-1.0.0.zip", b"v1.0.0-bytes"),
            is_published=True,
        )
        self.rel_v120 = Release.objects.create(
            module=self.module,
            version="1.2.0",
            changelog="Melhorias de desempenho e segurança.",
            package_file=SimpleUploadedFile("rn-1.2.0.zip", self.pkg_v120_bytes),
            is_published=True,
        )

    def _cleanup_media(self):
        self._media_override.disable()
        shutil.rmtree(self._tmp_media, ignore_errors=True)

    def test_full_ecosystem_and_autoupdate_cycle(self):
        auth_header = f"Bearer {self.license.api_key}"

        # 1. Sync
        sync_resp = self.client.get(
            reverse("licenses:api_sync"),
            HTTP_AUTHORIZATION=auth_header,
        )
        self.assertEqual(sync_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(sync_resp.data["client"]["name"], "RN PINTURAS E2E")
        self.assertEqual(sync_resp.data["modules_enabled"][0]["slug"], "rn-pinturas-core")

        # 2. Heartbeat
        hb_resp = self.client.post(
            reverse("licenses:api_heartbeat"),
            data={
                "installed_version": "1.0.0",
                "platform_version": "Django 6.1 / Python 3.14",
                "environment": "production",
            },
            format="json",
            HTTP_AUTHORIZATION=auth_header,
        )
        self.assertEqual(hb_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(hb_resp.data["connection_status"], "online")

        # 3. Check Update
        check_resp = self.client.get(
            reverse("releases:api_check"),
            {"module": "rn-pinturas-core", "current_version": "1.0.0"},
            HTTP_AUTHORIZATION=auth_header,
        )
        self.assertEqual(check_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(check_resp.data["update_available"])
        self.assertEqual(check_resp.data["latest_version"], "1.2.0")

        # 4. Download + SHA-256 + ReleaseDownloadLog
        dl_resp = self.client.get(
            reverse("releases:api_download", args=[self.rel_v120.pk]),
            HTTP_AUTHORIZATION=auth_header,
        )
        self.assertEqual(dl_resp.status_code, status.HTTP_200_OK)
        streamed = b"".join(dl_resp.streaming_content)
        self.assertEqual(streamed, self.pkg_v120_bytes)
        self.assertEqual(dl_resp["X-Package-SHA256"], hashlib.sha256(streamed).hexdigest())
        self.assertEqual(ReleaseDownloadLog.objects.count(), 1)

        # 5. Telemetry
        tel_resp = self.client.post(
            reverse("telemetry:api_logs_create"),
            data={
                "level": "INFO",
                "module_slug": "rn-pinturas-core",
                "message": "Atualização para 1.2.0 aplicada com sucesso.",
                "payload": {"from": "1.0.0", "to": "1.2.0"},
            },
            format="json",
            HTTP_AUTHORIZATION=auth_header,
        )
        self.assertEqual(tel_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(TelemetryLog.objects.count(), 1)


class Security2FACorsAndThrottleTests(APITestCase):
    """Cobre 2FA, headers de segurança, CORS restrito à API e Rate Limiting (429)."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username="sec_user")
        self.client_obj = Client.objects.create(name="Cliente Seguranca")
        self.license = License.objects.create(
            client=self.client_obj,
            site_url="https://seguro.vettryx.com.br",
        )

    def test_two_factor_routes_and_security_headers(self):
        login_resp = self.client.get(reverse("two_factor:login"))
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(login_resp["X-Content-Type-Options"], "nosniff")
        self.assertEqual(login_resp["X-Frame-Options"], "DENY")
        self.assertEqual(login_resp["Referrer-Policy"], "same-origin")

        self.client.force_login(self.user)
        profile_resp = self.client.get(reverse("two_factor:profile"))
        self.assertEqual(profile_resp.status_code, status.HTTP_200_OK)
        self.assertContains(profile_resp, "Autenticação em Dois Fatores")

        setup_resp = self.client.get(reverse("two_factor:setup"))
        self.assertEqual(setup_resp.status_code, status.HTTP_200_OK)

    @override_settings(CORS_ALLOWED_ORIGINS=["https://app.rnpinturas.com.br"])
    def test_cors_allows_only_configured_origins_on_api_routes(self):
        sync_url = reverse("licenses:api_sync")
        auth_header = f"Bearer {self.license.api_key}"

        allowed_resp = self.client.get(
            sync_url,
            HTTP_AUTHORIZATION=auth_header,
            HTTP_ORIGIN="https://app.rnpinturas.com.br",
        )
        self.assertEqual(allowed_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(
            allowed_resp.headers.get("Access-Control-Allow-Origin"),
            "https://app.rnpinturas.com.br",
        )

        blocked_resp = self.client.get(
            sync_url,
            HTTP_AUTHORIZATION=auth_header,
            HTTP_ORIGIN="https://origem-nao-autorizada.example.com",
        )
        self.assertEqual(blocked_resp.status_code, status.HTTP_200_OK)
        self.assertIsNone(blocked_resp.headers.get("Access-Control-Allow-Origin"))

    def test_api_rate_limiting_returns_429_when_exceeded(self):
        sync_url = reverse("licenses:api_sync")
        auth_header = f"Bearer {self.license.api_key}"

        with patch.object(LicenseRateThrottle, "get_rate", return_value="2/min"):
            resp1 = self.client.get(sync_url, HTTP_AUTHORIZATION=auth_header)
            resp2 = self.client.get(sync_url, HTTP_AUTHORIZATION=auth_header)
            resp3 = self.client.get(sync_url, HTTP_AUTHORIZATION=auth_header)

        self.assertEqual(resp1.status_code, status.HTTP_200_OK)
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(resp3.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
