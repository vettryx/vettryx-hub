"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/licenses/tests.py
==============================================================================

Suíte de testes para o endpoint de sincronização de licenças e para a rotação
segura de chaves de API (generate_new_api_key).
"""

import hashlib
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from clients.models import Client
from common.models import AuxModuleType, AuxPlatform
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from modules.models import Module
from rest_framework import status
from rest_framework.test import APITestCase
from telemetry.models import TelemetryLog

from integrations.django_client import (
    VettryxAuthError,
    VettryxHubClient,
    VettryxIntegrityError,
)
from licenses.admin import LicenseAdmin, generate_new_api_key
from licenses.forms import LicenseForm
from licenses.models import License, LicenseModulePermission

User = get_user_model()


class LicenseSyncAPITests(APITestCase):
    """Cobre GET /api/v1/licenses/sync/ e prevenção de consultas N+1."""

    def setUp(self):
        self.sync_url = reverse("licenses:api_sync")
        self.client_obj = Client.objects.create(name="Cliente Sync")

        self.wp = AuxPlatform.objects.create(name="WordPress")
        self.saas = AuxPlatform.objects.create(name="Web SaaS")
        self.core_type = AuxModuleType.objects.create(name="Core")
        self.premium_type = AuxModuleType.objects.create(name="Premium")

        self.mod_enabled = Module.objects.create(
            name="Módulo Core",
            platform=self.wp,
            module_type=self.core_type,
            slug="mod-core",
        )
        self.mod_os_core = Module.objects.create(
            name="Módulo OS Core",
            platform=self.saas,
            module_type=self.core_type,
            slug="mod-os-core",
        )
        self.mod_disabled = Module.objects.create(
            name="Módulo Desabilitado",
            platform=self.wp,
            module_type=self.premium_type,
            parent_core=self.mod_enabled,
            slug="mod-disabled",
        )
        self.mod_wp_upsell = Module.objects.create(
            name="Módulo Upsell WP",
            platform=self.wp,
            module_type=self.premium_type,
            parent_core=self.mod_enabled,
            slug="mod-wp-upsell",
        )
        self.mod_other_platform_upsell = Module.objects.create(
            name="Módulo Upsell SaaS",
            platform=self.saas,
            module_type=self.premium_type,
            parent_core=self.mod_os_core,
            slug="mod-upsell-saas",
        )
        self.mod_idle = Module.objects.create(
            name="Módulo Inativo",
            platform=self.wp,
            module_type=self.premium_type,
            parent_core=self.mod_enabled,
            slug="mod-idle",
            idle=True,
        )

        self.license = License.objects.create(
            client=self.client_obj,
            core_module=self.mod_enabled,
            site_url="https://site-sync.com.br",
        )

        LicenseModulePermission.objects.create(
            license=self.license,
            module=self.mod_enabled,
            is_enabled=True,
        )
        LicenseModulePermission.objects.create(
            license=self.license,
            module=self.mod_disabled,
            is_enabled=False,
        )
        LicenseModulePermission.objects.create(
            license=self.license,
            module=self.mod_idle,
            is_enabled=True,
        )

    def test_sync_returns_enabled_and_available_modules_filtered_by_core(self):
        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["client"]["uid"], self.client_obj.uid_formatted)
        self.assertEqual(response.data["client"]["name"], self.client_obj.name)
        self.assertEqual(response.data["license"]["status"], "active")
        self.assertEqual(response.data["license"]["site_url"], self.license.site_url)
        self.assertEqual(response.data["license"]["core_module"], "mod-core")

        self.license.refresh_from_db()
        self.assertIsNotNone(self.license.last_seen_at)
        self.assertEqual(self.license.connection_status, "online")

        enabled_slugs = [m["slug"] for m in response.data["modules_enabled"]]
        available_slugs = {m["slug"] for m in response.data["modules_available"]}

        self.assertEqual(enabled_slugs, ["mod-core"])
        # Vitrine filtrada: apenas addons ativos filhos de mod-core (sem módulo SaaS e sem inativo)
        self.assertEqual(available_slugs, {"mod-disabled", "mod-wp-upsell"})
        self.assertNotIn("mod-upsell-saas", available_slugs)
        self.assertNotIn("mod-idle", available_slugs)

    def test_sync_avoids_n_plus_one_queries(self):
        # Adiciona vários addons extras do mesmo Core para garantir número constante de queries
        for idx in range(5):
            mod = Module.objects.create(
                name=f"Módulo Extra {idx}",
                platform=self.wp,
                module_type=self.premium_type,
                parent_core=self.mod_enabled,
                slug=f"mod-extra-{idx}",
            )
            LicenseModulePermission.objects.create(
                license=self.license,
                module=mod,
                is_enabled=True,
            )

        # 4 queries fixas:
        # 1) Autenticação (License + Client + CoreModule via select_related)
        # 2) Atualização de last_seen_at da licença
        # 3) Permissões habilitadas (Permissions + Module + Platform + ModuleType)
        # 4) Catálogo de addons ativos do Core (Module + Platform + ModuleType)
        with self.assertNumQueries(4):
            response = self.client.get(
                self.sync_url,
                HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)


class LicenseCoreHierarchyIntegrityTests(TestCase):
    """Cobre as 3 travas de integridade Core/Addon em licenças, formulários e views."""

    def setUp(self):
        self.staff_user = User.objects.create_user(username="hier_staff", is_staff=True)
        self.client_obj = Client.objects.create(name="Cliente Hierarquia")
        self.wp = AuxPlatform.objects.create(name="WordPress")
        self.saas = AuxPlatform.objects.create(name="SaaS Web")
        self.core_type = AuxModuleType.objects.create(name="Core")
        self.addon_type = AuxModuleType.objects.create(name="Addon")

        self.wp_core = Module.objects.create(
            name="VETTRYX WP Core",
            platform=self.wp,
            module_type=self.core_type,
            slug="vettryx-wp-core",
        )
        self.wp_addon = Module.objects.create(
            name="VETTRYX WP SEO",
            platform=self.wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="vettryx-wp-seo",
        )
        self.os_core = Module.objects.create(
            name="VETTRYX OS Core",
            platform=self.saas,
            module_type=self.core_type,
            slug="vettryx-os-core",
        )
        self.os_addon = Module.objects.create(
            name="VETTRYX OS Financeiro",
            platform=self.saas,
            module_type=self.addon_type,
            parent_core=self.os_core,
            slug="vettryx-os-financeiro",
        )
        self.license = License.objects.create(
            client=self.client_obj,
            core_module=self.wp_core,
            site_url="https://hierarquia.com.br",
        )

    def test_blocks_mixing_modules_from_different_core_or_platform(self):
        # Tentar vincular Core OS ou Addon OS em licença de Core WP -> ValidationError
        with self.assertRaises(ValidationError):
            LicenseModulePermission.objects.create(
                license=self.license,
                module=self.os_core,
                is_enabled=True,
            )

        with self.assertRaises(ValidationError):
            LicenseModulePermission.objects.create(
                license=self.license,
                module=self.os_addon,
                is_enabled=True,
            )

        # Formulário também rejeita addons incompatíveis
        bad_form = LicenseForm(
            data={
                "client": self.client_obj.pk,
                "core_module": self.wp_core.pk,
                "site_url": "https://form-invalido.com.br",
                "environment": License.Environment.PRODUCTION,
                "idle": "False",
                "addons": [self.os_addon.pk],
            }
        )
        self.assertFalse(bad_form.is_valid())
        self.assertIn("addons", bad_form.errors)

    def test_enabling_addon_auto_enables_parent_core_and_blocks_disabling_core(self):
        # Habilitar addon WP ativa automaticamente o wp_core
        addon_perm = LicenseModulePermission.objects.create(
            license=self.license,
            module=self.wp_addon,
            is_enabled=True,
        )
        core_perm = LicenseModulePermission.objects.get(
            license=self.license,
            module=self.wp_core,
        )
        self.assertTrue(core_perm.is_enabled)

        # Tentar desativar o wp_core com addon ativo -> ValidationError
        core_perm.is_enabled = False
        with self.assertRaises(ValidationError):
            core_perm.save()

        # Pela view web, tentativa de desativar Core exibe erro e mantém Core ativo
        self.client.force_login(self.staff_user)
        resp = self.client.post(
            reverse("licenses_web:toggle_module", args=[self.license.pk, self.wp_core.pk]),
            follow=True,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        core_perm.refresh_from_db()
        self.assertTrue(core_perm.is_enabled)

        # Desativar o addon primeiro permite desativar o Core em seguida
        addon_perm.is_enabled = False
        addon_perm.save()
        core_perm.is_enabled = False
        core_perm.save()
        core_perm.refresh_from_db()
        self.assertFalse(core_perm.is_enabled)

    def test_license_detail_and_form_filter_modules_by_core(self):
        self.client.force_login(self.staff_user)
        detail_resp = self.client.get(reverse("licenses_web:detail", args=[self.license.pk]))
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertContains(detail_resp, "VETTRYX WP Core")
        self.assertContains(detail_resp, "VETTRYX WP SEO")
        self.assertNotContains(detail_resp, "VETTRYX OS Financeiro")

        # Criação via form habilita core_module e addon compatível automaticamente
        create_resp = self.client.post(
            reverse("licenses_web:create"),
            data={
                "client": self.client_obj.pk,
                "core_module": self.os_core.pk,
                "site_url": "https://erp.novocliente.com.br",
                "environment": License.Environment.PRODUCTION,
                "idle": "False",
                "addons": [self.os_addon.pk],
            },
            follow=True,
        )
        self.assertEqual(create_resp.status_code, status.HTTP_200_OK)
        created_lic = License.objects.get(site_url="https://erp.novocliente.com.br")
        self.assertEqual(created_lic.core_module_id, self.os_core.pk)
        enabled_slugs = set(
            created_lic.permissions.filter(is_enabled=True).values_list("module__slug", flat=True)
        )
        self.assertEqual(enabled_slugs, {"vettryx-os-core", "vettryx-os-financeiro"})


class LicenseKeyRotationAdminTests(APITestCase):
    """Cobre a action generate_new_api_key sem duplicar registros nem perder FKs."""

    def setUp(self):
        self.sync_url = reverse("licenses:api_sync")
        self.client_obj = Client.objects.create(name="Cliente Rotação")
        self.license = License.objects.create(
            client=self.client_obj,
            site_url="https://rotacao-segura.com.br",
        )
        platform = AuxPlatform.objects.create(name="WordPress")
        mod_type = AuxModuleType.objects.create(name="Core")
        module = Module.objects.create(
            name="Core WP",
            platform=platform,
            module_type=mod_type,
            slug="core-wp",
        )
        self.permission = LicenseModulePermission.objects.create(
            license=self.license,
            module=module,
            is_enabled=True,
        )
        self.telemetry_log = TelemetryLog.objects.create(
            license=self.license,
            level="INFO",
            module_slug="core-wp",
            message="Evento antes da rotação",
        )

    def test_generate_new_api_key_rotates_in_place_and_preserves_relations(self):
        old_uuid = self.license.uuid
        old_api_key = self.license.api_key

        request = RequestFactory().post("/admin/licenses/license/")
        request.session = {}
        request._messages = FallbackStorage(request)
        model_admin = LicenseAdmin(License, AdminSite())

        generate_new_api_key(
            model_admin,
            request,
            License.objects.filter(pk=self.license.pk),
        )

        # Não pode ter inserido uma segunda licença
        self.assertEqual(License.objects.count(), 1)

        self.license.refresh_from_db()
        self.assertEqual(self.license.uuid, old_uuid)
        self.assertNotEqual(self.license.api_key, old_api_key)

        # Chave antiga deve falhar com 401
        old_response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {old_api_key}",
        )
        self.assertEqual(old_response.status_code, status.HTTP_401_UNAUTHORIZED)

        # Nova chave deve autenticar com 200
        new_response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(new_response.status_code, status.HTTP_200_OK)

        # Permissões e logs continuam vinculados à mesma licença
        self.permission.refresh_from_db()
        self.telemetry_log.refresh_from_db()
        self.assertEqual(self.permission.license_id, old_uuid)
        self.assertEqual(self.telemetry_log.license_id, old_uuid)
        self.assertEqual(len(new_response.data["modules_enabled"]), 1)

    def test_web_views_list_rotate_key_and_toggle_module(self):
        user = User.objects.create_user(username="lic_user", is_staff=True)
        self.client.force_login(user)

        list_resp = self.client.get(reverse("licenses_web:list"))
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertContains(list_resp, self.license.site_url)

        detail_resp = self.client.get(reverse("licenses_web:detail", args=[self.license.pk]))
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertContains(detail_resp, str(self.license.api_key))

        # Rotaciona a api_key pela view web
        old_api_key = self.license.api_key
        rotate_resp = self.client.post(
            reverse("licenses_web:rotate_key", args=[self.license.pk]),
            follow=True,
        )
        self.assertEqual(rotate_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(License.objects.count(), 1)
        self.license.refresh_from_db()
        self.assertNotEqual(self.license.api_key, old_api_key)

        # Chave antiga falha e nova funciona na API
        self.assertEqual(
            self.client.get(
                self.sync_url, HTTP_AUTHORIZATION=f"Bearer {old_api_key}"
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.get(
                self.sync_url, HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}"
            ).status_code,
            status.HTTP_200_OK,
        )

        # Alterna permissão de módulo pela view web
        toggle_resp = self.client.post(
            reverse(
                "licenses_web:toggle_module",
                args=[self.license.pk, self.permission.module_id],
            ),
            follow=True,
        )
        self.assertEqual(toggle_resp.status_code, status.HTTP_200_OK)
        self.permission.refresh_from_db()
        self.assertFalse(self.permission.is_enabled)


class LicenseHeartbeatAndIntegrationTests(APITestCase):
    """Cobre Heartbeat API, connection_status e guia de conexão na UI."""

    def setUp(self):
        self.heartbeat_url = reverse("licenses:api_heartbeat")
        self.client_obj = Client.objects.create(name="RN Pinturas Ltda")
        self.license = License.objects.create(
            client=self.client_obj,
            site_url="https://app.rnpinturas.com.br",
        )

    def test_connection_status_never_online_and_stale(self):
        self.assertEqual(self.license.connection_status, "never")

        self.license.last_seen_at = timezone.now() - timedelta(hours=2)
        self.assertEqual(self.license.connection_status, "online")

        self.license.last_seen_at = timezone.now() - timedelta(hours=25)
        self.assertEqual(self.license.connection_status, "stale")

    def test_heartbeat_updates_instance_metadata_and_returns_online(self):
        response = self.client.post(
            self.heartbeat_url,
            data={
                "installed_version": "2.4.1",
                "platform_version": "Django 6.1 / Python 3.14",
                "environment": "staging",
            },
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "ok")
        self.assertEqual(response.data["license_status"], "active")
        self.assertEqual(response.data["connection_status"], "online")
        self.assertIn("server_time", response.data)

        self.license.refresh_from_db()
        self.assertIsNotNone(self.license.last_seen_at)
        self.assertEqual(self.license.installed_version, "2.4.1")
        self.assertEqual(self.license.platform_version, "Django 6.1 / Python 3.14")
        self.assertEqual(self.license.environment, License.Environment.STAGING)

    def test_heartbeat_rejects_invalid_environment_and_expired_or_idle_license(self):
        bad_env_resp = self.client.post(
            self.heartbeat_url,
            data={"environment": "invalid_env"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(bad_env_resp.status_code, status.HTTP_400_BAD_REQUEST)

        self.license.expiration_date = timezone.now() - timedelta(minutes=5)
        self.license.save(update_fields=["expiration_date"])
        expired_resp = self.client.post(
            self.heartbeat_url,
            data={"environment": "production"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(expired_resp.status_code, status.HTTP_401_UNAUTHORIZED)

        self.license.expiration_date = None
        self.license.idle = True
        self.license.save(update_fields=["expiration_date", "idle"])
        idle_resp = self.client.post(
            self.heartbeat_url,
            data={"environment": "production"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(idle_resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_license_detail_page_renders_health_and_connect_snippets(self):
        user = User.objects.create_user(username="hb_user", is_staff=True)
        self.client.force_login(user)

        self.license.last_seen_at = timezone.now()
        self.license.installed_version = "1.5.0"
        self.license.platform_version = "WP 6.7 / PHP 8.3"
        self.license.save(
            update_fields=["last_seen_at", "installed_version", "platform_version"]
        )

        resp = self.client.get(reverse("licenses_web:detail", args=[self.license.pk]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertContains(resp, "Conectar Aplicação")
        self.assertContains(resp, "VETTRYX_HUB_URL")
        self.assertContains(resp, "VETTRYX_LICENSE_KEY")
        self.assertContains(resp, "VETTRYX_MODULE_SLUG")
        self.assertContains(resp, "WP 6.7 / PHP 8.3")

        dash_resp = self.client.get(reverse("common:dashboard"))
        self.assertEqual(dash_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(dash_resp.context["kpis"]["online_instances"], 1)


class VettryxHubClientTests(TestCase):
    """Testa o cliente Python oficial `VettryxHubClient` com mocks HTTP."""

    def setUp(self):
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="vettryx_sdk_test_"))
        self.addCleanup(lambda: shutil.rmtree(self._tmp_dir, ignore_errors=True))
        self.sdk = VettryxHubClient(
            base_url="https://hub.vettryx.com.br",
            api_key="11111111-2222-3333-4444-555555555555",
        )

    @staticmethod
    def _mock_json_response(payload: dict, status_code: int = 200) -> MagicMock:
        resp = MagicMock()
        resp.status_code = status_code
        resp.json.return_value = payload
        resp.text = str(payload)
        resp.headers = {}
        return resp

    def test_sync_heartbeat_and_check_update_calls(self):
        with patch.object(self.sdk.session, "request") as mock_req:
            mock_req.return_value = self._mock_json_response({"license": {"status": "active"}})
            sync_data = self.sdk.sync_license()
            self.assertEqual(sync_data["license"]["status"], "active")
            self.assertEqual(
                mock_req.call_args.args,
                ("GET", "https://hub.vettryx.com.br/api/v1/licenses/sync/"),
            )

            mock_req.return_value = self._mock_json_response(
                {"status": "ok", "connection_status": "online"}
            )
            hb_data = self.sdk.send_heartbeat(
                installed_version="1.0.0",
                platform_version="Django 6.1",
                environment="production",
            )
            self.assertEqual(hb_data["connection_status"], "online")
            self.assertEqual(
                mock_req.call_args.args,
                ("POST", "https://hub.vettryx.com.br/api/v1/licenses/heartbeat/"),
            )

            mock_req.return_value = self._mock_json_response({"update_available": True})
            upd_data = self.sdk.check_update("rn-pinturas-core", "1.0.0")
            self.assertTrue(upd_data["update_available"])
            self.assertEqual(
                mock_req.call_args.kwargs["params"],
                {"module": "rn-pinturas-core", "current_version": "1.0.0", "channel": "stable"},
            )

    def test_auth_error_raises_vettryx_auth_error(self):
        with patch.object(self.sdk.session, "request") as mock_req:
            mock_req.return_value = self._mock_json_response(
                {"detail": "Chave inválida."},
                status_code=401,
            )
            with self.assertRaises(VettryxAuthError):
                self.sdk.sync_license()

    def test_download_update_validates_sha256_and_deletes_corrupted_file(self):
        pkg_bytes = b"PK\x03\x04conteudo-valido-release"
        valid_sha256 = hashlib.sha256(pkg_bytes).hexdigest()

        # 1. Download válido
        good_resp = MagicMock()
        good_resp.status_code = 200
        good_resp.headers = {"X-Package-SHA256": valid_sha256}
        good_resp.iter_content.return_value = [pkg_bytes[:10], pkg_bytes[10:]]

        good_dest = self._tmp_dir / "valid.zip"
        with patch.object(self.sdk.session, "request", return_value=good_resp):
            result_path = self.sdk.download_update(
                "/api/v1/releases/1/download/",
                good_dest,
                expected_sha256=valid_sha256,
            )

        self.assertEqual(result_path, good_dest)
        self.assertTrue(good_dest.exists())
        self.assertEqual(good_dest.read_bytes(), pkg_bytes)

        # 2. Download corrompido -> levanta VettryxIntegrityError e apaga o arquivo
        bad_resp = MagicMock()
        bad_resp.status_code = 200
        bad_resp.headers = {"X-Package-SHA256": valid_sha256}
        bad_resp.iter_content.return_value = [b"bytes-corrompidos"]

        bad_dest = self._tmp_dir / "corrupted.zip"
        with (
            patch.object(self.sdk.session, "request", return_value=bad_resp),
            self.assertRaises(VettryxIntegrityError),
        ):
            self.sdk.download_update(
                "/api/v1/releases/1/download/",
                bad_dest,
                expected_sha256=valid_sha256,
            )

        self.assertFalse(bad_dest.exists())
