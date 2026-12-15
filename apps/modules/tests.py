"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/modules/tests.py
==============================================================================

Suíte de testes para regras do catálogo de módulos.
"""

from common.models import AuxModuleType, AuxPlatform
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status

from modules.models import Module

User = get_user_model()


class ModuleModelTests(TestCase):
    """Cobre criação e normalização de slugs no catálogo de módulos."""

    def setUp(self):
        self.platform = AuxPlatform.objects.create(name="WordPress")
        self.module_type = AuxModuleType.objects.create(name="Premium")

    def test_slug_auto_generation_and_lowercase_normalization(self):
        module_auto = Module.objects.create(
            name="VETTRYX SEO Avançado",
            platform=self.platform,
            module_type=self.module_type,
            slug="",
        )
        self.assertEqual(module_auto.slug, "vettryx-seo-avancado")

        module_custom = Module.objects.create(
            name="VETTRYX Backup",
            platform=self.platform,
            module_type=self.module_type,
            slug="  VETTRYX-BACKUP-PRO  ",
        )
        self.assertEqual(module_custom.slug, "vettryx-backup-pro")

    def test_modules_list_web_view_renders_200_and_filters(self):
        user = User.objects.create_user(username="mod_user", is_staff=True)
        self.client.force_login(user)

        Module.objects.create(
            name="VETTRYX Core",
            platform=self.platform,
            module_type=self.module_type,
            slug="vettryx-core",
        )
        resp = self.client.get(reverse("modules:list"), {"platform": self.platform.pk})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertContains(resp, "VETTRYX Core")
