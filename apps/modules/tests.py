"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/modules/tests.py
==============================================================================

Suíte de testes para regras do catálogo de módulos.
"""

from common.models import AuxModuleType, AuxPlatform
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from rest_framework import status

from modules.forms import ModuleForm
from modules.models import Module

User = get_user_model()


class ModuleModelTests(TestCase):
    """Cobre criação, normalização de slugs e hierarquia Core/Addon no catálogo de módulos."""

    def setUp(self):
        self.platform_wp = AuxPlatform.objects.create(name="WordPress")
        self.platform_saas = AuxPlatform.objects.create(name="SaaS Web")
        self.core_type = AuxModuleType.objects.create(name="Core")
        self.addon_type = AuxModuleType.objects.create(name="Addon")
        self.wp_core = Module.objects.create(
            name="VETTRYX WP Core",
            platform=self.platform_wp,
            module_type=self.core_type,
            slug="vettryx-wp-core",
        )
        self.os_core = Module.objects.create(
            name="VETTRYX OS Core",
            platform=self.platform_saas,
            module_type=self.core_type,
            slug="vettryx-os-core",
        )

    def test_slug_auto_generation_and_lowercase_normalization(self):
        module_auto = Module.objects.create(
            name="VETTRYX SEO Avançado",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="",
        )
        self.assertEqual(module_auto.slug, "vettryx-seo-avancado")

        module_custom = Module.objects.create(
            name="VETTRYX Backup",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="  VETTRYX-BACKUP-PRO  ",
        )
        self.assertEqual(module_custom.slug, "vettryx-backup-pro")

    def test_parent_core_validation_rules(self):
        # 1. Core sem parent_core é válido
        valid_core = Module(
            name="Outro Core WP",
            platform=self.platform_wp,
            module_type=self.core_type,
            parent_core=None,
            slug="outro-core-wp",
        )
        valid_core.full_clean()
        self.assertTrue(valid_core.is_core)

        # 2. Core com parent_core deve falhar
        invalid_core_with_parent = Module(
            name="Core Invalido",
            platform=self.platform_wp,
            module_type=self.core_type,
            parent_core=self.wp_core,
            slug="core-invalido",
        )
        with self.assertRaises(ValidationError) as ctx:
            invalid_core_with_parent.full_clean()
        self.assertIn("parent_core", ctx.exception.message_dict)

        # 3. Addon sem parent_core deve falhar
        addon_without_parent = Module(
            name="Addon Sem Pai",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=None,
            slug="addon-sem-pai",
        )
        with self.assertRaises(ValidationError) as ctx:
            addon_without_parent.full_clean()
        self.assertIn("parent_core", ctx.exception.message_dict)

        # 4. Addon com Core da mesma plataforma é válido
        valid_addon = Module(
            name="WP SEO Pro",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="wp-seo-pro",
        )
        valid_addon.full_clean()
        valid_addon.save()
        self.assertFalse(valid_addon.is_core)

        # 5. Addon apontando para Core de outra plataforma deve falhar
        cross_platform_addon = Module(
            name="WP Com Pai OS",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.os_core,
            slug="wp-com-pai-os",
        )
        with self.assertRaises(ValidationError) as ctx:
            cross_platform_addon.full_clean()
        self.assertIn("parent_core", ctx.exception.message_dict)

        # 6. Addon apontando para outro Addon (não Core) deve falhar
        addon_with_addon_parent = Module(
            name="Sub Addon",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=valid_addon,
            slug="sub-addon",
        )
        with self.assertRaises(ValidationError) as ctx:
            addon_with_addon_parent.full_clean()
        self.assertIn("parent_core", ctx.exception.message_dict)

        # 7. ModuleForm também aplica validação rígida
        invalid_form = ModuleForm(
            data={
                "name": "Addon Form Invalido",
                "platform": self.platform_wp.pk,
                "module_type": self.addon_type.pk,
                "parent_core": self.os_core.pk,
                "slug": "addon-form-invalido",
                "idle": "False",
            }
        )
        self.assertFalse(invalid_form.is_valid())
        self.assertIn("parent_core", invalid_form.errors)

    def test_modules_list_web_view_renders_200_and_filters_by_parent_core(self):
        user = User.objects.create_user(username="mod_user", is_staff=True)
        self.client.force_login(user)

        addon_wp = Module.objects.create(
            name="VETTRYX WP Cache",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="vettryx-wp-cache",
        )
        addon_os = Module.objects.create(
            name="VETTRYX OS Financeiro",
            platform=self.platform_saas,
            module_type=self.addon_type,
            parent_core=self.os_core,
            slug="vettryx-os-financeiro",
        )

        resp = self.client.get(reverse("modules:list"), {"parent_core": self.wp_core.pk})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertContains(resp, addon_wp.name)
        self.assertNotContains(resp, addon_os.name)

        form_resp = self.client.get(reverse("modules:create"))
        self.assertEqual(form_resp.status_code, status.HTTP_200_OK)
        self.assertContains(form_resp, "vettryxModuleForm")
