"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/modules/tests.py
==============================================================================

Suíte de testes para regras do catálogo de módulos.
"""

import hashlib
import importlib
import json
import tempfile
from unittest.mock import MagicMock, patch

import requests
from common.models import AuxModuleType, AuxPlatform
from django.apps import apps as django_apps
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from releases.models import Release
from rest_framework import status

from modules.forms import ModuleForm
from modules.models import Module, ModuleAuditEvent
from modules.services import apply_module_metadata, dependency_risk, sync_module_from_github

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

    def test_declared_version_model_and_form(self):
        for value in ("", "1.2.3-rc.1", "inválida"):
            with self.subTest(value=value):
                self.wp_core.declared_version = value
                form = ModuleForm(instance=self.wp_core, data={
                    "name": self.wp_core.name,
                    "slug": self.wp_core.slug,
                    "platform": self.platform_wp.pk,
                    "module_type": self.core_type.pk,
                    "idle": "False",
                    "declared_version": value,
                })
                if value == "inválida":
                    with self.assertRaises(ValidationError) as error:
                        self.wp_core.full_clean()
                    self.assertIn("declared_version", error.exception.message_dict)
                    self.assertIn("declared_version", form.errors)
                else:
                    self.wp_core.full_clean()
                    self.assertTrue(form.is_valid(), form.errors)

    def test_declared_version_sync(self):
        ci_token = f"ci-version-{self.wp_core.pk}-test"
        self.enterContext(override_settings(VETTRYX_CI_PUBLISH_TOKEN=ci_token))

        def sync(**fields):
            return self.client.post(
                reverse("modules_api:api_sync_metadata"),
                {"module_slug": self.wp_core.slug, **fields},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {ci_token}",
            )

        self.wp_core.declared_version = "1.0.0"
        self.wp_core.save()
        response = sync(declared_version=" 1.1.0 ")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["declared_version"], "1.1.0")
        self.wp_core.refresh_from_db()
        self.assertEqual(self.wp_core.declared_version, "1.1.0")
        self.assertIsNotNone(self.wp_core.metadata_synced_at)
        event = ModuleAuditEvent.objects.get(module=self.wp_core, event_type="metadata_sync")
        self.assertIn("Versão declarada: 1.0.0 → 1.1.0", event.details)
        for fields in ({"tech_stack": {}}, {"declared_version": None}):
            self.assertEqual(sync(**fields).json()["declared_version"], "1.1.0")
        for invalid in ("v1.0.0", "abc", 123):
            response = sync(declared_version=invalid)
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("SemVer", response.json()["detail"])
        self.wp_core.refresh_from_db()
        self.assertEqual(self.wp_core.declared_version, "1.1.0")
        self.assertEqual(sync(declared_version=" ").json()["declared_version"], "")

    def test_declared_version_catalog_and_detail(self):
        self.client.force_login(User.objects.create_user(username="catalog", is_staff=True))
        addon = Module.objects.create(
            name="Addon", slug="addon", platform=self.platform_wp,
            module_type=self.addon_type, parent_core=self.wp_core, declared_version="2.3.4",
        )
        self.wp_core.declared_version = "9.9.9"
        self.wp_core.save()
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            Release.objects.create(
                module=self.wp_core, version="4.5.6", is_published=True,
                package_file=SimpleUploadedFile("core.zip", b"core"),
            )
            listing = self.client.get(reverse("modules:list"))
            self.assertContains(listing, "v4.5.6", count=2)
            self.assertNotContains(listing, "v9.9.9")
            self.assertContains(listing, "v2.3.4")
            self.assertContains(listing, "Declarada")
            self.assertContains(listing, "via Core v4.5.6")
            self.assertContains(listing, "Sem release", count=1)
            detail = self.client.get(reverse("modules:detail", args=[addon.pk]))
            self.assertContains(detail, "Versão Declarada")
            self.assertContains(detail, "v2.3.4")
            self.assertContains(detail, "v4.5.6")
            self.assertContains(detail, 'class="vx-table-actions"')
            self.assertContains(detail, 'class="vx-btn vx-btn--secondary vx-btn--sm"')
            self.assertContains(detail, hashlib.sha256(b"core").hexdigest())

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

    def test_compact_module_actions_and_core_badge(self):
        self.client.force_login(User.objects.create_user(username="actions", is_staff=True))
        response = self.client.get(reverse("modules:list"))
        marker = f'data-core-toggle="{self.wp_core.pk}"'
        row = response.content.decode().split(marker, 1)[1].split("</tr>", 1)[0]
        self.assertEqual(row.count("vx-btn--sm"), 2)
        for label in ("Detalhes", "Editar"):
            self.assertIn(f'title="{label}"', row)
            self.assertIn(f"</span> {label}</a>", row)
        self.assertIn('class="vtx-role-controls"', row)
        self.assertContains(response, '<section class="vtx-card" id="vx-list" data-datatable-ajax>')
        self.assertContains(response, 'class="vtx-card-header"', count=1)
        self.assertNotContains(response, '<div class="vtx-card vtx-card-body">')
        detail = self.client.get(reverse("modules:detail", args=[self.wp_core.pk]))
        for route in ("modules:toggle_idle", "modules:delete"):
            url = reverse(route, args=[self.wp_core.pk])
            self.assertNotIn(url, row)
            self.assertContains(detail, url)
        toggle = reverse("modules:toggle_idle", args=[self.wp_core.pk])
        form = detail.content.decode().split(f'action="{toggle}"', 1)[1].split("</form>", 1)[0]
        self.assertIn("Inativar", form)
        self.assertNotIn("Reativar", form)
        self.assertLess(row.index("Core Base"), row.index("<span>vettryx-wp-core</span>"))

    def test_module_tree_and_filtered_context(self):
        self.client.force_login(User.objects.create_user(username="tree", is_staff=True))
        self.wp_core.name = "VETTRYX Solutions"
        self.wp_core.save()
        url = reverse("modules:list")

        def addon(slug, name):
            return Module.objects.create(
                name=name, slug=slug, module_type=self.addon_type,
                platform=self.platform_wp, parent_core=self.wp_core, declared_version="1.0.0",
            )

        clients = addon("clients", "Clientes")
        with CaptureQueriesContext(connection) as baseline:
            self.client.get(url)
        addon("orders", "Pedidos").depends_on.add(clients)
        addon("rooms", "Salas")
        addon("services", "Serviços")
        addon("materials", "Materiais")
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)
        self.assertLessEqual(len(queries), len(baseline))
        html = response.content.decode()
        rows = html.split(f'data-core-group="{self.wp_core.pk}"')
        self.assertIn(self.wp_core.name, rows[0].split("<tbody")[-1])
        self.assertContains(response, "5 módulos")
        self.assertNotContains(response, "Módulos sem Core Pai")
        for row, slug in zip(
            rows[1:], ["clients", "materials", "orders", "rooms", "services"], strict=True
        ):
            self.assertIn(f">{slug}</span>", row.split("</tr>")[0])

        partial = self.client.get(url, {"q": "orders"}, HTTP_HX_REQUEST="true")
        self.assertContains(partial, self.wp_core.name)
        self.assertContains(partial, "1 de 5 módulos")
        self.assertContains(partial, "Requer: Clientes")
        self.assertContains(partial, f'data-core-group="{self.wp_core.pk}"', count=1)
        self.assertNotContains(partial, self.os_core.name)
        self.assertContains(self.client.get(url, {"q": "inexistente"}), "Nenhum módulo")

    def test_module_tree_keeps_large_groups_and_orphans(self):
        self.client.force_login(User.objects.create_user(username="large", is_staff=True))
        Module.objects.bulk_create([
            Module(
                name=f"Item {i}", slug=f"item-{i}", platform=self.platform_wp,
                module_type=self.addon_type, parent_core=self.wp_core if i else None,
            )
            for i in range(22)
        ])
        response = self.client.get(reverse("modules:list"), {"records_per_page": 10})
        self.assertContains(response, f'data-core-group="{self.wp_core.pk}"', count=21)
        self.assertContains(response, "Módulos sem Core Pai")
        self.assertIsNone(response.context["module_groups"][-1]["core"])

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

    def test_dependency_graph_validation_and_properties(self):
        addon_a = Module.objects.create(
            name="WP Cache Pro",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="wp-cache-pro",
            dependencies_health=[
                {"name": "monolog/monolog", "current": "3.5.0", "latest": "3.7.0", "outdated": True},
                {"name": "psr/log", "current": "3.0.0", "latest": "3.0.0", "outdated": False},
            ],
        )
        addon_b = Module.objects.create(
            name="WP Speed",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="wp-speed",
        )
        self.assertEqual(addon_a.outdated_libraries_count, 1)
        self.assertEqual(addon_a.monitored_libraries_count, 2)

        # Dependência na mesma plataforma é válida
        addon_b.depends_on.add(addon_a)
        addon_b.full_clean()

        # Auto-dependência deve falhar
        addon_a.depends_on.add(addon_a)
        with self.assertRaises(ValidationError) as ctx_self:
            addon_a.full_clean()
        self.assertIn("depends_on", ctx_self.exception.message_dict)
        addon_a.depends_on.clear()

        # Dependência de outra plataforma deve falhar
        addon_a.depends_on.add(self.os_core)
        with self.assertRaises(ValidationError) as ctx_cross:
            addon_a.full_clean()
        self.assertIn("depends_on", ctx_cross.exception.message_dict)
        addon_a.depends_on.clear()

        # latest_release ordena corretamente por SemVer (1.10.0 > 1.2.0)
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                Release.objects.create(
                    module=self.wp_core,
                    version="1.2.0",
                    is_published=True,
                    package_file=SimpleUploadedFile("wp-1.2.0.zip", b"v12"),
                )
                r_latest = Release.objects.create(
                    module=self.wp_core,
                    version="1.10.0",
                    is_published=True,
                    package_file=SimpleUploadedFile("wp-1.10.0.zip", b"v110"),
                )
                self.assertEqual(self.wp_core.latest_release.pk, r_latest.pk)

    def test_dependency_risk(self):
        for latest, level in (
            ("1.2.10", "low"),
            ("1.3.0-beta.1+build", "medium"),
            ("2.0.0", "high"),
            ("1.2", "unknown"),
            ("1.02.4", "unknown"),
            ("1.2.4-01", "unknown"),
            ("1.2.2", "unknown"),
            (None, "unknown"),
        ):
            with self.subTest(latest=latest):
                self.assertEqual(dependency_risk("1.2.3", latest), level)

    @override_settings(GITHUB_TOKEN=hashlib.sha256(b"fixture").hexdigest())
    @patch("modules.services.requests.post")
    def test_safe_update(self, post):
        mod = self.wp_core
        mod.repository_url = "https://github.com/example/project"
        mod.dependencies_health = [{"outdated": True}]
        mod.save()
        url = reverse("modules:safe_update", args=[mod.pk])
        self.client.post(url)
        post.assert_not_called()
        self.client.force_login(User.objects.create_user(username="operator", is_staff=True))
        self.assertEqual(self.client.get(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        events = mod.audit_events.filter(title="Atualização segura (CI)", actor="operator")
        with override_settings(GITHUB_TOKEN=""):
            self.client.post(url)
            self.assertIn("Intenção", events.get().details)
        post.assert_not_called()
        post.return_value.status_code = status.HTTP_204_NO_CONTENT
        self.client.post(url)
        post.assert_called_once()
        self.assertEqual(
            post.call_args.args[0],
            "https://api.github.com/repos/example/project/actions/workflows/safe-update.yml/dispatches",
        )
        self.assertEqual(post.call_args.kwargs["json"], {"ref": "main"})
        self.assertTrue(events.filter(details__contains="aceita").exists())
        post.side_effect = requests.Timeout()
        self.client.post(url)
        self.assertTrue(events.filter(details__contains="Não foi possível").exists())
        post.reset_mock()
        mod.repository_url = "https://example.org/example/project"
        mod.save()
        self.client.post(url)
        mod.repository_url = "https://github.com/example/project"
        mod.dependencies_health = []
        mod.save()
        self.client.post(url)
        post.assert_not_called()

    def test_module_detail_overview_and_github_sync_endpoint(self):
        user = User.objects.create_user(username="mod_overview_staff", is_staff=True)
        self.client.force_login(user)

        self.wp_core.repository_url = "https://github.com/vettryx/vettryx-wp-core"
        self.wp_core.tech_stack = {"language": "PHP 8.3", "framework": "WordPress 6.6"}
        self.wp_core.dependencies_health = [
            {"name": "guzzlehttp/guzzle", "current": "7.8.0", "latest": "7.9.2", "outdated": True}
        ]
        self.wp_core.save()

        addon = Module.objects.create(
            name="WP Analytics",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="wp-analytics",
        )
        addon.depends_on.add(self.wp_core)

        detail_resp = self.client.get(reverse("modules:detail", args=[self.wp_core.pk]))
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertContains(detail_resp, "VETTRYX WP Core")
        self.assertContains(detail_resp, 'class="vx-kpi-grid vx-bi-grid"')
        self.assertContains(detail_resp, 'class="vx-kpi-title"', count=4)
        self.assertContains(detail_resp, 'class="vx-bi-grid"')
        self.assertContains(detail_resp, 'class="vtx-grid vtx-grid-3"')
        self.assertNotContains(detail_resp, "Copiar SHA-256")
        self.assertContains(detail_resp, "PHP 8.3")
        self.assertContains(detail_resp, "guzzlehttp/guzzle")
        self.assertContains(detail_resp, "Médio")
        self.assertContains(detail_resp, "Disparar Atualização Segura (CI)")
        self.assertContains(detail_resp, "WP Analytics")

        # POST /modules/<pk>/sync-github/ mockando GitHub API + zipball
        mock_repo = MagicMock(status_code=200)
        mock_repo.json.return_value = {
            "html_url": "https://github.com/vettryx/vettryx-wp-core",
            "description": "Plugin core oficial da VETTRYX Tech",
            "language": "PHP",
        }
        mock_release = MagicMock(status_code=200, headers={})
        mock_release.json.return_value = [
            {
                "tag_name": "v2.1.0",
                "body": "- Suporte ao PHP 8.3",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-12-15T12:00:00Z",
                "assets": [],
                "zipball_url": "https://api.github.com/repos/vettryx/vettryx-wp-core/zipball/v2.1.0",
            }
        ]
        mock_empty_tags = MagicMock(status_code=200, headers={})
        mock_empty_tags.json.return_value = []
        mock_zip = MagicMock(status_code=200, content=b"PK\x03\x04github-release-v2.1.0")

        with tempfile.TemporaryDirectory() as tmp_media:
            with (
                override_settings(MEDIA_ROOT=tmp_media),
                patch(
                    "modules.services.requests.get",
                    side_effect=[mock_repo, mock_release, mock_empty_tags, mock_zip],
                ),
            ):
                sync_resp = self.client.post(
                    reverse("modules:sync_github", args=[self.wp_core.pk]),
                    follow=True,
                )

        self.assertEqual(sync_resp.status_code, status.HTTP_200_OK)
        self.wp_core.refresh_from_db()
        self.assertIsNotNone(self.wp_core.metadata_synced_at)
        self.assertTrue(Release.objects.filter(module=self.wp_core, version="2.1.0").exists())

    def test_github_sync_redirects_with_error_on_network_or_unexpected_failure(self):
        self.client.force_login(User.objects.create_user(username="sync_error", is_staff=True))
        url = reverse("modules:sync_github", args=[self.wp_core.pk])
        detail = reverse("modules:detail", args=[self.wp_core.pk])
        repo = MagicMock(status_code=200)
        repo.json.return_value = {"name": "wp-core"}
        releases = MagicMock(status_code=200, headers={})
        releases.json.return_value = [{"tag_name": "v1.0.0", "zipball_url": "https://api.github.com/zip"}]
        tags = MagicMock(status_code=200, headers={})
        tags.json.return_value = []
        for responses, expected in (
            ([requests.Timeout()], "Tempo limite"),
            ([repo, requests.ConnectionError()], "Falha de conexão"),
            ([repo, releases, tags, requests.ReadTimeout()], "Tempo limite"),
            ([RuntimeError("interno")], "Não foi possível"),
        ):
            with self.subTest(expected=expected), patch(
                "modules.services.requests.get", side_effect=responses
            ) as get:
                response = self.client.post(url, follow=True)
                self.assertEqual(response.redirect_chain, [(detail, 302)])
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                notice, = messages.get_messages(response.wsgi_request)
                self.assertEqual(notice.level, messages.ERROR)
                self.assertIn(expected, str(notice))
                self.assertEqual(get.call_count, len(responses))
                for call in get.call_args_list:
                    self.assertEqual(call.kwargs["timeout"], (5, 10))

    def test_github_sync_stops_when_total_deadline_expires(self):
        with (
            patch("modules.services.monotonic", side_effect=[0, 1, 21]),
            patch("modules.services.requests.get") as get,
        ):
            get.return_value.status_code = 200
            get.return_value.json.return_value = {"name": "wp-core"}
            result = sync_module_from_github(self.wp_core)
        self.assertFalse(result["ok"])
        self.assertIn("Tempo limite", result["message"])
        get.assert_called_once()

    def test_metadata_detects_ui_core_and_displays_dependent(self):
        ui_core = Module.objects.create(
            name="UI Core",
            slug="vettryx-ui-core",
            platform=self.platform_saas,
            module_type=self.core_type,
        )
        existing = Module.objects.create(
            name="Base", slug="base", platform=self.platform_saas, module_type=self.core_type,
        )
        self.os_core.depends_on.add(existing)
        token = f"ci-meta-{ui_core.pk}"
        payload = {
            "module_slug": self.os_core.slug,
            "dependencies_health": [
                {"name": "vettryx-ui-core", "current": "1.5.1"},
                {"name": self.os_core.slug},
                {"name": self.wp_core.slug},
                {"name": "pacote-externo"},
            ],
        }
        with override_settings(VETTRYX_CI_PUBLISH_TOKEN=token):
            for _ in range(2):
                response = self.client.post(
                    reverse("modules_api:api_sync_metadata"),
                    data=json.dumps(payload),
                    content_type="application/json",
                    HTTP_AUTHORIZATION=f"Bearer {token}",
                )
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertCountEqual(self.os_core.depends_on.all(), [existing, ui_core])

        self.client.force_login(User.objects.create_user(username="deps", is_staff=True))
        detail = self.client.get(reverse("modules:detail", args=[ui_core.pk]))
        self.assertContains(detail, "Dependentes")
        self.assertContains(detail, self.os_core.name)
        self.assertEqual(list(detail.context["dependents_required_by"]), [self.os_core])

    def test_metadata_merges_normalized_and_explicit_dependencies(self):
        addon = Module.objects.create(
            name="Addon", slug="addon", platform=self.platform_saas,
            module_type=self.addon_type, parent_core=self.os_core,
        )
        package = Module.objects.create(
            name="UI Core", slug="vettryx-ui-core", platform=self.platform_saas,
            module_type=self.core_type,
        )
        health = [{"name": " VETTRYX_UI_CORE "}]
        for explicit in ([self.os_core.slug], []):
            changed, error = apply_module_metadata(
                addon, dependencies_health=health, depends_on_slugs=explicit,
            )
            self.assertTrue(changed)
            self.assertIsNone(error)
            self.assertCountEqual(addon.depends_on.all(), [package, self.os_core])

    def test_module_metadata_sync_api_endpoint(self):
        ci_token = f"ci-meta-{self.wp_core.pk}-token"
        addon = Module.objects.create(
            name="WP Forms",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="wp-forms",
        )
        url = reverse("modules_api:api_sync_metadata")

        with override_settings(VETTRYX_CI_PUBLISH_TOKEN=ci_token):
            # Sem token -> 401/403
            unauth_resp = self.client.post(
                url,
                data=json.dumps({"module_slug": addon.slug}),
                content_type="application/json",
            )
            self.assertIn(
                unauth_resp.status_code,
                (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
            )

            # Payload válido com token CI/CD -> 200
            ok_resp = self.client.post(
                url,
                data=json.dumps(
                    {
                        "module_slug": addon.slug,
                        "repository_url": "https://github.com/vettryx/wp-forms",
                        "tech_stack": {"language": "PHP 8.3", "framework": "WordPress 6.7"},
                        "dependencies_health": [
                            {
                                "name": "symfony/mailer",
                                "current": "7.0.0",
                                "latest": "7.2.0",
                                "outdated": True,
                            }
                        ],
                        "depends_on": [self.wp_core.slug],
                    }
                ),
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {ci_token}",
            )
            self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
            addon.refresh_from_db()
            self.assertEqual(addon.repository_url, "https://github.com/vettryx/wp-forms")
            self.assertEqual(addon.tech_stack["language"], "PHP 8.3")
            self.assertEqual(addon.outdated_libraries_count, 1)
            self.assertEqual(
                list(addon.depends_on.values_list("slug", flat=True)), [self.wp_core.slug]
            )
            self.assertIsNotNone(addon.metadata_synced_at)

            # Dependência cross-platform -> 400
            cross_resp = self.client.post(
                url,
                data=json.dumps({"module_slug": addon.slug, "depends_on": [self.os_core.slug]}),
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {ci_token}",
            )
            self.assertEqual(cross_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_github_sync_paginates_all_historical_releases_and_is_idempotent(self):
        self.wp_core.repository_url = "https://github.com/vettryx/vettryx-wp-core"
        self.wp_core.save(update_fields=["repository_url"])

        mock_repo = MagicMock(status_code=200)
        mock_repo.json.return_value = {
            "html_url": "https://github.com/vettryx/vettryx-wp-core",
            "description": "Core WP",
            "language": "PHP",
        }

        page_2_url = "https://api.github.com/repos/vettryx/vettryx-wp-core/releases?per_page=100&page=2"
        mock_page_1 = MagicMock(
            status_code=200,
            headers={"Link": f'<{page_2_url}>; rel="next"'},
        )
        mock_page_1.json.return_value = [
            {
                "tag_name": "v1.2.0",
                "body": "### Novidades\n- Integração completa",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-12-10T15:30:00Z",
                "assets": [
                    {
                        "name": "vettryx-wp-core-1.2.0.zip",
                        "browser_download_url": "https://github.com/vettryx/vettryx-wp-core/releases/download/v1.2.0/vettryx-wp-core-1.2.0.zip",
                    }
                ],
                "zipball_url": "https://api.github.com/repos/vettryx/vettryx-wp-core/zipball/v1.2.0",
            },
            {
                "tag_name": "v1.2.0-beta.1",
                "body": "- Beta inicial",
                "prerelease": True,
                "draft": False,
                "published_at": "2026-12-05T10:00:00Z",
                "assets": [],
                "zipball_url": "https://api.github.com/repos/vettryx/vettryx-wp-core/zipball/v1.2.0-beta.1",
            },
            {
                "tag_name": "v9.9.9",
                "body": "Rascunho ignorado",
                "prerelease": False,
                "draft": True,
                "assets": [],
                "zipball_url": "https://api.github.com/zip/draft",
            },
            {
                "tag_name": "nightly",
                "body": "Tag não SemVer ignorada",
                "prerelease": False,
                "draft": False,
                "assets": [],
                "zipball_url": "https://api.github.com/zip/nightly",
            },
        ]

        mock_page_2 = MagicMock(status_code=200, headers={})
        mock_page_2.json.return_value = [
            {
                "tag_name": "v0.9.0",
                "body": "- Primeira versão histórica",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-06-01T10:00:00Z",
                "assets": [],
                "zipball_url": "https://api.github.com/repos/vettryx/vettryx-wp-core/zipball/v0.9.0",
            }
        ]

        zip_120 = b"PK\x03\x04wp-core-1.2.0"
        zip_beta = b"PK\x03\x04wp-core-1.2.0-beta.1"
        zip_090 = b"PK\x03\x04wp-core-0.9.0"

        mock_empty_tags = MagicMock(status_code=200, headers={})
        mock_empty_tags.json.return_value = []

        with tempfile.TemporaryDirectory() as tmp_media:
            with (
                override_settings(MEDIA_ROOT=tmp_media),
                patch(
                    "modules.services.requests.get",
                    side_effect=[
                        mock_repo,
                        mock_page_1,
                        mock_page_2,
                        mock_empty_tags,
                        MagicMock(status_code=200, content=zip_120),
                        MagicMock(status_code=200, content=zip_beta),
                        MagicMock(status_code=200, content=zip_090),
                    ],
                ),
            ):
                result = sync_module_from_github(self.wp_core)

            self.assertTrue(result["ok"])
            self.assertEqual(result["releases_imported"], 3)
            self.assertEqual(result["releases_updated"], 0)
            self.assertEqual(result["release_version"], "1.2.0")
            self.assertEqual(Release.objects.filter(module=self.wp_core).count(), 3)

            rel_120 = Release.objects.get(module=self.wp_core, version="1.2.0")
            self.assertEqual(rel_120.channel, Release.Channel.STABLE)
            self.assertEqual(rel_120.sha256, hashlib.sha256(zip_120).hexdigest())
            self.assertEqual(rel_120.published_at.year, 2026)
            self.assertEqual(rel_120.published_at.month, 12)
            self.assertEqual(rel_120.published_at.day, 10)

            rel_beta = Release.objects.get(module=self.wp_core, version="1.2.0-beta.1")
            self.assertEqual(rel_beta.channel, Release.Channel.BETA)

            rel_090 = Release.objects.get(module=self.wp_core, version="0.9.0")
            self.assertEqual(rel_090.channel, Release.Channel.STABLE)
            self.assertEqual(rel_090.published_at.month, 6)

            # Segunda execução idempotente: atualiza apenas changelog alterado sem baixar zips de novo
            mock_page_1_updated = MagicMock(
                status_code=200,
                headers={"Link": f'<{page_2_url}>; rel="next"'},
            )
            mock_page_1_updated.json.return_value = [
                {
                    "tag_name": "v1.2.0",
                    "body": "### Novidades\n- Integração completa revisada",
                    "prerelease": False,
                    "draft": False,
                    "published_at": "2026-12-10T15:30:00Z",
                    "assets": [],
                    "zipball_url": "https://api.github.com/zip/v1.2.0",
                },
                mock_page_1.json.return_value[1],
            ]

            with (
                override_settings(MEDIA_ROOT=tmp_media),
                patch(
                    "modules.services.requests.get",
                    side_effect=[mock_repo, mock_page_1_updated, mock_page_2, mock_empty_tags],
                ) as mock_get,
            ):
                second_result = sync_module_from_github(self.wp_core)

            self.assertTrue(second_result["ok"])
            self.assertEqual(second_result["releases_imported"], 0)
            self.assertEqual(second_result["releases_updated"], 1)
            self.assertEqual(Release.objects.filter(module=self.wp_core).count(), 3)
            self.assertEqual(mock_get.call_count, 4)
            rel_120.refresh_from_db()
            self.assertIn("revisada", rel_120.changelog)
            self.assertEqual(rel_120.sha256, hashlib.sha256(zip_120).hexdigest())

    def test_github_sync_handles_private_api_assets_zipball_fallback_and_failed_download(self):
        self.wp_core.repository_url = "https://github.com/vettryx/vettryx-wp-core"
        self.wp_core.save(update_fields=["repository_url"])

        mock_repo = MagicMock(status_code=200)
        mock_repo.json.return_value = {
            "html_url": "https://github.com/vettryx/vettryx-wp-core",
            "description": "Core WP Privado",
            "language": "PHP",
        }
        # Ordem propositalmente embaralhada + sem asset em v0.5.0 e falha de download em v0.1.0
        mock_releases = MagicMock(status_code=200, headers={})
        mock_releases.json.return_value = [
            {
                "tag_name": "v0.5.0",
                "body": "- Release intermediária sem asset",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-03-01T10:00:00Z",
                "assets": [],
                "zipball_url": "https://api.github.com/repos/vettryx/vettryx-wp-core/zipball/v0.5.0",
            },
            {
                "tag_name": "v0.1.0",
                "body": "- Release histórica sem arquivo disponível",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-01-10T09:00:00Z",
                "assets": [],
                "zipball_url": "https://api.github.com/repos/vettryx/vettryx-wp-core/zipball/v0.1.0",
            },
            {
                "tag_name": "v1.0.0",
                "body": "- Asset privado via API",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-06-01T12:00:00Z",
                "assets": [
                    {
                        "name": "vettryx-wp-core-1.0.0.zip",
                        "url": "https://api.github.com/repos/vettryx/vettryx-wp-core/releases/assets/99",
                        "browser_download_url": "https://github.com/vettryx/vettryx-wp-core/releases/download/v1.0.0/vettryx-wp-core-1.0.0.zip",
                    }
                ],
                "zipball_url": "https://api.github.com/repos/vettryx/vettryx-wp-core/zipball/v1.0.0",
            },
        ]

        mock_empty_tags = MagicMock(status_code=200, headers={})
        mock_empty_tags.json.return_value = []
        zip_050 = b"PK\x03\x04zipball-0.5.0"
        zip_100 = b"PK\x03\x04private-asset-1.0.0"

        with tempfile.TemporaryDirectory() as tmp_media:
            with (
                override_settings(MEDIA_ROOT=tmp_media),
                patch(
                    "modules.services.requests.get",
                    side_effect=[
                        mock_repo,
                        mock_releases,
                        mock_empty_tags,
                        MagicMock(status_code=200, content=zip_050),
                        MagicMock(status_code=404, content=b""),
                        MagicMock(status_code=200, content=zip_100),
                    ],
                ) as mock_get,
            ):
                result = sync_module_from_github(self.wp_core)

            self.assertTrue(result["ok"])
            self.assertEqual(result["releases_imported"], 3)
            self.assertEqual(result["release_version"], "1.0.0")
            self.assertEqual(self.wp_core.latest_release.version, "1.0.0")

            rel_010 = Release.objects.get(module=self.wp_core, version="0.1.0")
            self.assertFalse(bool(rel_010.package_file))
            self.assertEqual(rel_010.sha256, "")
            self.assertTrue(rel_010.is_published)

            rel_050 = Release.objects.get(module=self.wp_core, version="0.5.0")
            self.assertEqual(rel_050.sha256, hashlib.sha256(zip_050).hexdigest())

            rel_100 = Release.objects.get(module=self.wp_core, version="1.0.0")
            self.assertEqual(rel_100.sha256, hashlib.sha256(zip_100).hexdigest())

            # Confirma header Accept: application/octet-stream na URL da API do asset privado
            asset_call = mock_get.call_args_list[-1]
            self.assertIn("/releases/assets/99", asset_call.args[0])
            self.assertEqual(asset_call.kwargs["headers"]["Accept"], "application/octet-stream")
            self.assertTrue(asset_call.kwargs["allow_redirects"])

    def test_core_sync_propagates_to_addons_with_repo_and_addon_without_repo_inherits_releases(self):
        self.wp_core.repository_url = "https://github.com/vettryx/vettryx-wp-core"
        self.wp_core.save(update_fields=["repository_url"])

        addon_with_repo = Module.objects.create(
            name="WP Pro Addon",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="wp-pro-addon",
            repository_url="https://github.com/vettryx/wp-pro-addon",
        )
        addon_no_repo = Module.objects.create(
            name="WP Embedded Addon",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="wp-embedded-addon",
            repository_url="",
        )

        mock_core_repo = MagicMock(status_code=200)
        mock_core_repo.json.return_value = {
            "html_url": "https://github.com/vettryx/vettryx-wp-core",
            "description": "Core",
            "language": "PHP",
        }
        mock_core_rels = MagicMock(status_code=200, headers={})
        mock_core_rels.json.return_value = [
            {
                "tag_name": "v1.5.0",
                "body": "- Release do Core",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-11-01T10:00:00Z",
                "assets": [],
                "zipball_url": "https://api.github.com/zip/core-1.5.0",
            }
        ]

        mock_child_repo = MagicMock(status_code=200)
        mock_child_repo.json.return_value = {
            "html_url": "https://github.com/vettryx/wp-pro-addon",
            "description": "Addon",
            "language": "PHP",
        }
        mock_child_rels = MagicMock(status_code=200, headers={})
        mock_child_rels.json.return_value = [
            {
                "tag_name": "v2.0.0",
                "body": "- Release própria do Addon",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-11-02T10:00:00Z",
                "assets": [],
                "zipball_url": "https://api.github.com/zip/addon-2.0.0",
            }
        ]

        mock_empty_tags = MagicMock(status_code=200, headers={})
        mock_empty_tags.json.return_value = []

        with tempfile.TemporaryDirectory() as tmp_media:
            with (
                override_settings(MEDIA_ROOT=tmp_media),
                patch(
                    "modules.services.requests.get",
                    side_effect=[
                        mock_core_repo,
                        mock_core_rels,
                        mock_empty_tags,
                        MagicMock(status_code=200, content=b"PK\x03\x04core"),
                        mock_child_repo,
                        mock_child_rels,
                        mock_empty_tags,
                        MagicMock(status_code=200, content=b"PK\x03\x04addon"),
                    ],
                ),
            ):
                result = sync_module_from_github(self.wp_core, actor="andre")

        self.assertTrue(result["ok"])
        self.assertEqual(result["children_synced"], 1)
        self.assertTrue(Release.objects.filter(module=self.wp_core, version="1.5.0").exists())
        self.assertTrue(Release.objects.filter(module=addon_with_repo, version="2.0.0").exists())

        # Addon sem repositório próprio herda releases do Core Pai com badge "Via <Core Pai>"
        staff_user = User.objects.create_user(username="modules_inherit_staff", is_staff=True)
        self.client.force_login(staff_user)
        resp = self.client.get(reverse("modules:detail", args=[addon_no_repo.pk]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertContains(resp, "v1.5.0")
        self.assertContains(resp, "Via VETTRYX WP Core")

    def test_child_sync_uses_parent_github_repository(self):
        self.os_core.name = "VETTRYX Solutions"
        self.os_core.repository_url = "https://github.com/vettryx/vettryx-solutions"
        self.os_core.save()
        child = Module.objects.create(
            name="Clients", slug="clients", parent_core=self.os_core,
            platform=self.platform_saas, module_type=self.addon_type,
        )
        self.client.force_login(User.objects.create_user(username="sync", is_staff=True))
        for url in ("", "https://github.com/vettryx/clients", "https://example.org/clients"):
            with self.subTest(url=url), patch("modules.services.requests.get") as get:
                child.repository_url = url
                child.save()
                get.return_value.status_code = 200
                get.return_value.headers = {}
                get.return_value.json.side_effect = [{"name": "vettryx-solutions"}, [], []]
                response = self.client.post(
                    reverse("modules:sync_github", args=[child.pk]), follow=True
                )
                self.assertContains(response, "Via VETTRYX Solutions")
                self.assertEqual(response.context["object"], child)
                base = "https://api.github.com/repos/vettryx/vettryx-solutions"
                self.assertEqual(
                    [call.args[0].split("?")[0] for call in get.call_args_list],
                    [base, base + "/releases", base + "/tags"],
                )
                child.refresh_from_db()
                self.assertEqual(child.repository_url, url)
        with patch("modules.services.requests.get") as get:
            get.return_value.status_code = 403
            self.assertFalse(sync_module_from_github(child)["ok"])
            get.assert_called_once()

    def test_module_audit_events_recorded_and_rendered_in_history_tab(self):
        staff_user = User.objects.create_user(username="modules_staff", is_staff=True)
        self.client.force_login(staff_user)

        # 1. Criação via web -> event_type="created"
        create_resp = self.client.post(
            reverse("modules:create"),
            data={
                "name": "WP Auditoria",
                "platform": self.platform_wp.pk,
                "module_type": self.addon_type.pk,
                "parent_core": self.wp_core.pk,
                "slug": "wp-auditoria",
                "repository_url": "https://github.com/vettryx/wp-auditoria",
                "idle": "False",
                "notes": "Módulo inicial",
            },
            follow=True,
        )
        self.assertEqual(create_resp.status_code, status.HTTP_200_OK)
        mod = Module.objects.get(slug="wp-auditoria")
        self.assertTrue(
            ModuleAuditEvent.objects.filter(
                module=mod,
                event_type=ModuleAuditEvent.EventType.CREATED,
                actor="modules_staff",
            ).exists()
        )

        # 2. Edição via web adicionando dependência -> "updated" + "dependency_changed"
        edit_resp = self.client.post(
            reverse("modules:update", args=[mod.pk]),
            data={
                "name": "WP Auditoria",
                "platform": self.platform_wp.pk,
                "module_type": self.addon_type.pk,
                "parent_core": self.wp_core.pk,
                "slug": "wp-auditoria",
                "repository_url": "https://github.com/vettryx/wp-auditoria",
                "depends_on": [self.wp_core.pk],
                "idle": "False",
                "notes": "Módulo editado",
            },
            follow=True,
        )
        self.assertEqual(edit_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(
            ModuleAuditEvent.objects.filter(
                module=mod, event_type=ModuleAuditEvent.EventType.UPDATED
            ).exists()
        )
        self.assertTrue(
            ModuleAuditEvent.objects.filter(
                module=mod, event_type=ModuleAuditEvent.EventType.DEPENDENCY_CHANGED
            ).exists()
        )

        # 3. Auditoria técnica CI/CD -> "metadata_sync"
        ci_token = f"ci-audit-{mod.pk}-token"
        with override_settings(VETTRYX_CI_PUBLISH_TOKEN=ci_token):
            meta_resp = self.client.post(
                reverse("modules_api:api_sync_metadata"),
                data=json.dumps(
                    {
                        "module_slug": mod.slug,
                        "dependencies_health": [
                            {"name": "pkg/a", "current": "1.0", "latest": "2.0", "outdated": True}
                        ],
                    }
                ),
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {ci_token}",
            )
            self.assertEqual(meta_resp.status_code, status.HTTP_200_OK)

            # 4. Publicação via CI/CD -> "release_published"
            with tempfile.TemporaryDirectory() as tmp_media:
                with override_settings(MEDIA_ROOT=tmp_media):
                    pub_resp = self.client.post(
                        reverse("releases:api_publish"),
                        data={
                            "module_slug": mod.slug,
                            "version": "1.0.0",
                            "package_file": SimpleUploadedFile("aud-1.0.0.zip", b"PK\x03\x04zip"),
                        },
                        format="multipart",
                        HTTP_AUTHORIZATION=f"Bearer {ci_token}",
                    )
                    self.assertEqual(pub_resp.status_code, status.HTTP_201_CREATED)

        self.assertTrue(
            ModuleAuditEvent.objects.filter(
                module=mod, event_type=ModuleAuditEvent.EventType.METADATA_SYNC, actor="CI/CD"
            ).exists()
        )
        self.assertTrue(
            ModuleAuditEvent.objects.filter(
                module=mod, event_type=ModuleAuditEvent.EventType.RELEASE_PUBLISHED, actor="CI/CD"
            ).exists()
        )

        detail_resp = self.client.get(reverse("modules:detail", args=[mod.pk]))
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertContains(detail_resp, "Histórico do Módulo")
        self.assertContains(detail_resp, "Auditoria técnica recebida via CI/CD")
        self.assertContains(detail_resp, "Release v1.0.0 (stable) publicada via CI/CD")

    def test_github_sync_imports_plain_git_tags_without_formal_releases_and_survives_storage_error(
        self,
    ):
        self.wp_core.repository_url = "https://github.com/vettryx/vettryx-wp-core"
        self.wp_core.save(update_fields=["repository_url"])

        mock_repo = MagicMock(status_code=200)
        mock_repo.json.return_value = {
            "html_url": "https://github.com/vettryx/vettryx-wp-core",
            "description": "Core WP",
            "language": "PHP",
        }
        mock_releases = MagicMock(status_code=200, headers={})
        mock_releases.json.return_value = [
            {
                "tag_name": "v0.8.0",
                "body": "- Release formal",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-08-01T10:00:00Z",
                "assets": [],
                "zipball_url": "https://api.github.com/zip/v0.8.0",
            }
        ]
        mock_tags = MagicMock(status_code=200, headers={})
        mock_tags.json.return_value = [
            {"name": "v0.8.0", "zipball_url": "https://api.github.com/zip/tag-v0.8.0"},
            {"name": "v0.7.0", "zipball_url": "https://api.github.com/zip/tag-v0.7.0"},
            {"name": "v0.1.0", "zipball_url": "https://api.github.com/zip/tag-v0.1.0"},
        ]

        with tempfile.TemporaryDirectory() as tmp_media:
            with (
                override_settings(MEDIA_ROOT=tmp_media),
                patch(
                    "modules.services.requests.get",
                    side_effect=[
                        mock_repo,
                        mock_releases,
                        mock_tags,
                        MagicMock(status_code=200, content=b"PK\x03\x04zip-0.8.0"),
                        MagicMock(status_code=200, content=b"PK\x03\x04zip-0.7.0"),
                        MagicMock(status_code=200, content=b"PK\x03\x04zip-0.1.0"),
                    ],
                ),
                patch(
                    "django.db.models.fields.files.FieldFile.save",
                    side_effect=[None, None, OSError("SFTP offline")],
                ),
            ):
                result = sync_module_from_github(self.wp_core, actor="andre")

        self.assertTrue(result["ok"])
        self.assertEqual(result["releases_imported"], 3)
        self.assertEqual(result["release_version"], "0.8.0")
        self.assertEqual(self.wp_core.latest_release.version, "0.8.0")
        self.assertEqual(Release.objects.filter(module=self.wp_core).count(), 3)

        rel_010 = Release.objects.get(module=self.wp_core, version="0.1.0")
        self.assertFalse(bool(rel_010.package_file))
        self.assertEqual(rel_010.sha256, "")
        self.assertEqual(rel_010.file_size, 0)
        self.assertTrue(
            ModuleAuditEvent.objects.filter(
                module=self.wp_core,
                event_type=ModuleAuditEvent.EventType.GITHUB_SYNC,
                actor="andre",
            ).exists()
        )

    def test_github_sync_records_audit_event_on_api_failure(self):
        self.wp_core.repository_url = "https://github.com/vettryx/inexistente"
        self.wp_core.save(update_fields=["repository_url"])

        mock_404 = MagicMock(status_code=404)
        with patch("modules.services.requests.get", return_value=mock_404):
            result = sync_module_from_github(self.wp_core, actor="andre")

        self.assertFalse(result["ok"])
        event = ModuleAuditEvent.objects.filter(
            module=self.wp_core,
            event_type=ModuleAuditEvent.EventType.GITHUB_SYNC,
            title="Sincronização com GitHub falhou",
            actor="andre",
        ).first()
        self.assertIsNotNone(event)
        self.assertIn("404", event.details)

    def test_backfill_migration_populates_audit_events_idempotently(self):
        mod = Module.objects.create(
            name="Modulo Legado",
            platform=self.platform_wp,
            module_type=self.core_type,
            slug="modulo-legado",
            repository_url="https://github.com/vettryx/modulo-legado",
            metadata_synced_at=timezone.now(),
        )
        Release.objects.create(
            module=mod,
            version="0.9.0",
            channel=Release.Channel.STABLE,
            is_published=True,
        )
        ModuleAuditEvent.objects.filter(module=mod).delete()

        migration_mod = importlib.import_module("modules.migrations.0007_populate_module_audit_events")
        migration_mod.populate_initial_module_audit_events(django_apps, None)

        first_count = ModuleAuditEvent.objects.filter(module=mod).count()
        self.assertEqual(first_count, 3)
        self.assertTrue(
            ModuleAuditEvent.objects.filter(module=mod, event_type="created").exists()
        )
        self.assertTrue(
            ModuleAuditEvent.objects.filter(module=mod, event_type="github_sync").exists()
        )
        self.assertTrue(
            ModuleAuditEvent.objects.filter(module=mod, event_type="release_published").exists()
        )

        # Segunda execução deve ser idempotente (zero duplicatas)
        migration_mod.populate_initial_module_audit_events(django_apps, None)
        self.assertEqual(ModuleAuditEvent.objects.filter(module=mod).count(), first_count)
