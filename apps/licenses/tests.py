"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/licenses/tests.py
==============================================================================

Suíte de testes para o endpoint de sincronização de licenças e para a rotação
segura de chaves de API (generate_new_api_key).
"""

from clients.models import Client
from common.models import AuxModuleType, AuxPlatform
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory
from django.urls import reverse
from modules.models import Module
from rest_framework import status
from rest_framework.test import APITestCase
from telemetry.models import TelemetryLog

from licenses.admin import LicenseAdmin, generate_new_api_key
from licenses.models import License, LicenseModulePermission

User = get_user_model()


class LicenseSyncAPITests(APITestCase):
    """Cobre GET /api/v1/licenses/sync/ e prevenção de consultas N+1."""

    def setUp(self):
        self.sync_url = reverse("licenses:api_sync")
        self.client_obj = Client.objects.create(name="Cliente Sync")
        self.license = License.objects.create(
            client=self.client_obj,
            site_url="https://site-sync.com.br",
        )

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
        self.mod_disabled = Module.objects.create(
            name="Módulo Desabilitado",
            platform=self.wp,
            module_type=self.premium_type,
            slug="mod-disabled",
        )
        self.mod_available_only = Module.objects.create(
            name="Módulo Upsell",
            platform=self.saas,
            module_type=self.premium_type,
            slug="mod-upsell",
        )
        self.mod_idle = Module.objects.create(
            name="Módulo Inativo",
            platform=self.wp,
            module_type=self.premium_type,
            slug="mod-idle",
            idle=True,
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

    def test_sync_returns_enabled_and_available_modules_correctly(self):
        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["license"]["status"], "active")
        self.assertEqual(response.data["license"]["site_url"], self.license.site_url)

        enabled_slugs = [m["slug"] for m in response.data["modules_enabled"]]
        available_slugs = {m["slug"] for m in response.data["modules_available"]}

        self.assertEqual(enabled_slugs, ["mod-core"])
        self.assertEqual(available_slugs, {"mod-core", "mod-disabled", "mod-upsell"})
        self.assertNotIn("mod-idle", available_slugs)

    def test_sync_avoids_n_plus_one_queries(self):
        # Adiciona vários módulos extras para garantir número constante de queries
        for idx in range(5):
            mod = Module.objects.create(
                name=f"Módulo Extra {idx}",
                platform=self.wp if idx % 2 == 0 else self.saas,
                module_type=self.core_type if idx % 2 == 0 else self.premium_type,
                slug=f"mod-extra-{idx}",
            )
            LicenseModulePermission.objects.create(
                license=self.license,
                module=mod,
                is_enabled=True,
            )

        # 3 queries fixas:
        # 1) Autenticação (License + Client via select_related)
        # 2) Permissões habilitadas (Permissions + Module + Platform + ModuleType)
        # 3) Catálogo de módulos ativos (Module + Platform + ModuleType)
        with self.assertNumQueries(3):
            response = self.client.get(
                self.sync_url,
                HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)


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
        user = User.objects.create_user(username="lic_user")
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
