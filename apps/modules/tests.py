"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/modules/tests.py
==============================================================================

Suíte de testes para regras do catálogo de módulos.
"""

from common.models import AuxModuleType, AuxPlatform
from django.test import TestCase

from modules.models import Module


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
