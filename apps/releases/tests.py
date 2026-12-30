"""
==============================================================================
Módulo: Testes Automatizados da Central de Releases (Releases Tests)
Caminho: apps/releases/tests.py
==============================================================================

Cobre cálculo de SHA-256 e file_size, comparação SemVer, validações, endpoints
M2M (`/api/v1/releases/check/` e `/download/`) e views web `/releases/`.
"""

import hashlib
import shutil
import tempfile
import uuid
from datetime import timedelta

from clients.models import Client
from common.models import AuxModuleType, AuxPlatform
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from licenses.models import License, LicenseModulePermission
from modules.models import Module
from rest_framework import status
from rest_framework.test import APITestCase
from vettryx_ui_core.markdown import render_release_inline, render_release_notes

from releases.models import Release, ReleaseDownloadLog, parse_semver

User = get_user_model()


class TempMediaMixin:
    """Isola MEDIA_ROOT em diretório temporário para não poluir o repositório."""

    def setUp(self):
        self._temp_media_dir = tempfile.mkdtemp(prefix="vettryx_releases_test_")
        self._media_override = override_settings(MEDIA_ROOT=self._temp_media_dir)
        self._media_override.enable()
        self.addCleanup(self._cleanup_temp_media)
        super().setUp()

    def _cleanup_temp_media(self):
        self._media_override.disable()
        shutil.rmtree(self._temp_media_dir, ignore_errors=True)


class ReleaseModelAndSemVerTests(TempMediaMixin, TestCase):
    """Cobre regras de domínio de Release, SHA-256, validações e SemVer."""

    def setUp(self):
        super().setUp()
        self.platform = AuxPlatform.objects.create(name="WordPress")
        self.module_type = AuxModuleType.objects.create(name="Core")
        self.module = Module.objects.create(
            name="VETTRYX WP Core",
            platform=self.platform,
            module_type=self.module_type,
            slug="vettryx-wp-core",
        )

    def test_semver_comparison_precedence(self):
        self.assertGreater(parse_semver("1.10.0"), parse_semver("1.2.0"))
        self.assertGreater(parse_semver("1.0.0"), parse_semver("1.0.0-rc.1"))
        self.assertGreater(parse_semver("1.0.0-rc.1"), parse_semver("1.0.0-beta.2"))
        self.assertGreater(parse_semver("1.0.0-beta.10"), parse_semver("1.0.0-beta.2"))

        with self.assertRaises(ValueError):
            parse_semver("v1.0.0")

    def test_auto_computes_sha256_file_size_and_published_at(self):
        content_v1 = b"PK\x03\x04conteudo-pacote-v1"
        expected_hash_v1 = hashlib.sha256(content_v1).hexdigest()

        release = Release.objects.create(
            module=self.module,
            version="1.0.0",
            package_file=SimpleUploadedFile("plugin-1.0.0.zip", content_v1),
            is_published=True,
        )

        self.assertEqual(release.sha256, expected_hash_v1)
        self.assertEqual(release.file_size, len(content_v1))
        self.assertIsNotNone(release.published_at)
        self.assertEqual(release.download_filename, "vettryx-wp-core-1.0.0.zip")

        # Substituir o arquivo recalcula SHA-256 e file_size automaticamente
        content_v2 = b"PK\x03\x04conteudo-substituido-maior-v1"
        expected_hash_v2 = hashlib.sha256(content_v2).hexdigest()
        release.package_file = SimpleUploadedFile("plugin-1.0.0.tar.gz", content_v2)
        release.save()

        self.assertEqual(release.sha256, expected_hash_v2)
        self.assertEqual(release.file_size, len(content_v2))
        self.assertEqual(release.download_filename, "vettryx-wp-core-1.0.0.tar.gz")

    def test_unique_module_version_constraint(self):
        Release.objects.create(
            module=self.module,
            version="1.0.0",
            package_file=SimpleUploadedFile("pkg.zip", b"zip-bytes"),
        )
        with self.assertRaises(IntegrityError):
            Release.objects.create(
                module=self.module,
                version="1.0.0",
                package_file=SimpleUploadedFile("pkg2.zip", b"zip-bytes-2"),
            )

    def test_validates_semver_and_allowed_extensions(self):
        invalid_version_rel = Release(
            module=self.module,
            version="versao-invalida",
            package_file=SimpleUploadedFile("pkg.zip", b"zip"),
        )
        with self.assertRaises(ValidationError):
            invalid_version_rel.full_clean()

        invalid_ext_rel = Release(
            module=self.module,
            version="1.2.3-rc.1",
            package_file=SimpleUploadedFile("malware.php", b"<?php echo 1;"),
        )
        with self.assertRaises(ValidationError):
            invalid_ext_rel.full_clean()


class ReleaseAutoUpdateAPITests(TempMediaMixin, APITestCase):
    """Cobre /api/v1/releases/check/ e /api/v1/releases/<pk>/download/."""

    def setUp(self):
        super().setUp()
        self.check_url = reverse("releases:api_check")
        self.client_obj = Client.objects.create(name="Cliente AutoUpdate")
        self.license_allowed = License.objects.create(
            client=self.client_obj,
            site_url="https://autorizado.com.br",
        )
        self.license_denied = License.objects.create(
            client=self.client_obj,
            site_url="https://sem-permissao.com.br",
        )
        self.license_expired = License.objects.create(
            client=self.client_obj,
            site_url="https://expirado.com.br",
            expiration_date=timezone.now() - timedelta(hours=1),
        )

        platform = AuxPlatform.objects.create(name="WordPress")
        mod_type = AuxModuleType.objects.create(name="Core")
        self.module = Module.objects.create(
            name="VETTRYX WP Core",
            platform=platform,
            module_type=mod_type,
            slug="vettryx-wp-core",
        )
        LicenseModulePermission.objects.create(
            license=self.license_allowed,
            module=self.module,
            is_enabled=True,
        )

        self.pkg_120_bytes = b"PK\x03\x04release-1.2.0-bytes"
        self.pkg_1100_bytes = b"PK\x03\x04release-1.10.0-latest-bytes"

        self.rel_120 = Release.objects.create(
            module=self.module,
            version="1.2.0",
            channel=Release.Channel.STABLE,
            changelog="Release 1.2.0",
            package_file=SimpleUploadedFile("wp-1.2.0.zip", self.pkg_120_bytes),
            is_published=True,
        )
        self.rel_1100 = Release.objects.create(
            module=self.module,
            version="1.10.0",
            channel=Release.Channel.STABLE,
            changelog="Correções críticas na 1.10.0",
            min_platform_version="6.5",
            package_file=SimpleUploadedFile("wp-1.10.0.zip", self.pkg_1100_bytes),
            is_published=True,
            is_mandatory=True,
        )
        self.rel_draft = Release.objects.create(
            module=self.module,
            version="9.9.9",
            channel=Release.Channel.STABLE,
            changelog="Rascunho interno",
            package_file=SimpleUploadedFile("wp-9.9.9.zip", b"draft-bytes"),
            is_published=False,
        )

    def test_check_returns_highest_published_semver_and_ignores_drafts(self):
        response = self.client.get(
            self.check_url,
            {"module": "vettryx-wp-core", "current_version": "1.2.0"},
            HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["module"], "vettryx-wp-core")
        self.assertEqual(response.data["channel"], "stable")
        self.assertEqual(response.data["current_version"], "1.2.0")
        self.assertEqual(response.data["latest_version"], "1.10.0")
        self.assertTrue(response.data["update_available"])
        self.assertTrue(response.data["is_mandatory"])
        self.assertEqual(response.data["min_platform_version"], "6.5")
        self.assertEqual(response.data["sha256"], self.rel_1100.sha256)
        self.assertEqual(response.data["file_size"], len(self.pkg_1100_bytes))
        self.assertIn(f"/api/v1/releases/{self.rel_1100.pk}/download/", response.data["download_url"])

    def test_check_returns_update_available_false_when_already_up_to_date(self):
        response = self.client.get(
            self.check_url,
            {"module": "vettryx-wp-core", "current_version": "1.10.0"},
            HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["update_available"])
        self.assertEqual(response.data["latest_version"], "1.10.0")

    def test_check_returns_null_when_no_published_release_in_channel(self):
        response = self.client.get(
            self.check_url,
            {"module": "vettryx-wp-core", "current_version": "1.0.0", "channel": "beta"},
            HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["update_available"])
        self.assertIsNone(response.data["latest_version"])
        self.assertIsNone(response.data["download_url"])

    def test_check_accepts_both_module_parameters(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}")
        params = {"current_version": "3.3.2", "channel": "stable"}
        expected = self.client.get(self.check_url, {**params, "module": self.module.slug})
        self.assertEqual(expected.status_code, status.HTTP_200_OK)
        for query in (
            {"module_slug": self.module.slug},
            {"module": "", "module_slug": self.module.slug},
            {"module": self.module.slug, "module_slug": "outro"},
        ):
            with self.subTest(query=query):
                response = self.client.get(self.check_url, {**params, **query})
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.json(), expected.json())

    def test_check_requires_nonempty_module(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}")
        for query in (
            {},
            {"current_version": "3.3.2"},
            {"current_version": "3.3.2", "module": "", "module_slug": ""},
        ):
            with self.subTest(query=query):
                response = self.client.get(self.check_url, query)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_check_security_and_validation_errors(self):
        # 403 para licença sem permissão no módulo
        resp_403 = self.client.get(
            self.check_url,
            {"module": "vettryx-wp-core", "current_version": "1.0.0"},
            HTTP_AUTHORIZATION=f"Bearer {self.license_denied.api_key}",
        )
        self.assertEqual(resp_403.status_code, status.HTTP_403_FORBIDDEN)

        # 401 para licença expirada
        resp_401 = self.client.get(
            self.check_url,
            {"module": "vettryx-wp-core", "current_version": "1.0.0"},
            HTTP_AUTHORIZATION=f"Bearer {self.license_expired.api_key}",
        )
        self.assertEqual(resp_401.status_code, status.HTTP_401_UNAUTHORIZED)

        # 400 para parâmetros ausentes ou SemVer inválida
        resp_missing = self.client.get(
            self.check_url,
            {"module": "vettryx-wp-core"},
            HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}",
        )
        self.assertEqual(resp_missing.status_code, status.HTTP_400_BAD_REQUEST)

        resp_bad_semver = self.client.get(
            self.check_url,
            {"module": "vettryx-wp-core", "current_version": "invalida"},
            HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}",
        )
        self.assertEqual(resp_bad_semver.status_code, status.HTTP_400_BAD_REQUEST)

    def test_download_streams_file_with_sha256_header_and_logs_audit(self):
        download_url = reverse("releases:api_download", args=[self.rel_1100.pk])
        response = self.client.get(
            download_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}",
            HTTP_X_FORWARDED_FOR="203.0.113.42, 10.0.0.1",
            HTTP_USER_AGENT="VETTRYX-WP-Updater/1.2",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = b"".join(response.streaming_content)
        self.assertEqual(body, self.pkg_1100_bytes)
        self.assertEqual(response["X-Package-SHA256"], hashlib.sha256(body).hexdigest())
        self.assertIn("vettryx-wp-core-1.10.0.zip", response["Content-Disposition"])

        self.assertEqual(ReleaseDownloadLog.objects.count(), 1)
        log = ReleaseDownloadLog.objects.get()
        self.assertEqual(log.release_id, self.rel_1100.pk)
        self.assertEqual(log.license_id, self.license_allowed.pk)
        self.assertEqual(log.ip_address, "203.0.113.42")
        self.assertEqual(log.user_agent, "VETTRYX-WP-Updater/1.2")

    def test_download_accepts_package_media_types(self):
        url = reverse("releases:api_download", args=[self.rel_1100.pk])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}")
        for accept in ("application/zip", "application/octet-stream", "*/*"):
            with self.subTest(accept=accept):
                response = self.client.get(url, HTTP_ACCEPT=accept)
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response["Content-Type"], "application/zip")
                self.assertTrue(response["Content-Disposition"].startswith("attachment;"))
                self.assertEqual(response["X-Package-SHA256"], self.rel_1100.sha256)
                self.assertEqual(b"".join(response.streaming_content), self.pkg_1100_bytes)

    def test_download_returns_json_errors_for_zip_accept(self):
        for release, license_obj, expected in (
            (self.rel_1100, self.license_expired, status.HTTP_401_UNAUTHORIZED),
            (self.rel_1100, self.license_denied, status.HTTP_403_FORBIDDEN),
            (self.rel_draft, self.license_allowed, status.HTTP_404_NOT_FOUND),
        ):
            with self.subTest(expected=expected):
                response = self.client.get(
                    reverse("releases:api_download", args=[release.pk]),
                    HTTP_AUTHORIZATION=f"Bearer {license_obj.api_key}",
                    HTTP_ACCEPT="application/zip",
                )
                self.assertEqual(response.status_code, expected)
                self.assertIn("detail", response.json())
        self.assertFalse(ReleaseDownloadLog.objects.exists())

    def test_download_blocks_unpermitted_license_and_unpublished_release(self):
        # 403 sem permissão no módulo
        resp_403 = self.client.get(
            reverse("releases:api_download", args=[self.rel_1100.pk]),
            HTTP_AUTHORIZATION=f"Bearer {self.license_denied.api_key}",
        )
        self.assertEqual(resp_403.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(ReleaseDownloadLog.objects.count(), 0)

        # 404 para release não publicada (rascunho)
        resp_404 = self.client.get(
            reverse("releases:api_download", args=[self.rel_draft.pk]),
            HTTP_AUTHORIZATION=f"Bearer {self.license_allowed.api_key}",
        )
        self.assertEqual(resp_404.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(ReleaseDownloadLog.objects.count(), 0)


class ReleaseWebViewsTests(TempMediaMixin, TestCase):
    """Cobre proteção de login, listagem HTMX, upload, detalhe e publicação web."""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(username="rel_user", is_staff=True)
        platform = AuxPlatform.objects.create(name="WordPress")
        mod_type = AuxModuleType.objects.create(name="Core")
        self.module = Module.objects.create(
            name="VETTRYX WP Core",
            platform=platform,
            module_type=mod_type,
            slug="vettryx-wp-core",
        )

    def test_releases_web_routes_require_login(self):
        login_url = reverse("two_factor:login")
        for url in (reverse("releases_web:list"), reverse("releases_web:create")):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
            self.assertTrue(resp["Location"].startswith(login_url))

    def test_create_list_detail_and_toggle_publish_via_web(self):
        self.client.force_login(self.user)

        pkg_bytes = b"PK\x03\x04upload-web-release-1.0.0"
        create_resp = self.client.post(
            reverse("releases_web:create"),
            data={
                "module": self.module.pk,
                "version": "1.0.0",
                "channel": Release.Channel.STABLE,
                "package_file": SimpleUploadedFile("web-pkg.zip", pkg_bytes),
                "min_platform_version": "6.5",
                "changelog": "Lançamento inicial",
                "idle": "False",
            },
            follow=True,
        )
        self.assertEqual(create_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(Release.objects.count(), 1)

        release = Release.objects.get()
        self.assertEqual(release.sha256, hashlib.sha256(pkg_bytes).hexdigest())
        self.assertFalse(release.is_published)
        self.assertContains(create_resp, release.sha256)

        # Toggle publicação -> publica e define published_at
        toggle_resp = self.client.post(
            reverse("releases_web:toggle_publish", args=[release.pk]),
            follow=True,
        )
        self.assertEqual(toggle_resp.status_code, status.HTTP_200_OK)
        release.refresh_from_db()
        self.assertTrue(release.is_published)
        self.assertIsNotNone(release.published_at)

        # Listagem web + HTMX partial + Dashboard KPI
        list_resp = self.client.get(reverse("releases_web:list"))
        self.assertContains(list_resp, 'placeholder="Buscar versão, módulo..."')
        self.assertNotContains(list_resp, 'Buscar versão, módulo ou changelog...')
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertContains(list_resp, "v1.0.0")

        htmx_resp = self.client.get(
            reverse("releases_web:list"),
            {"order_by": "-campo_invalido"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(htmx_resp.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(htmx_resp, "releases/partials/table.html")
        self.assertEqual(htmx_resp.context["current_ordering"], "-created_at")

        dash_resp = self.client.get(reverse("common:dashboard"))
        self.assertEqual(dash_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(dash_resp.context["kpis"]["published_releases"], 1)


class ReleasePublishCIAPITests(TempMediaMixin, APITestCase):
    """Cobre POST /api/v1/releases/publish/ autenticado por VETTRYX_CI_PUBLISH_TOKEN."""

    def setUp(self):
        super().setUp()
        self.ci_token = f"ci-test-{uuid.uuid4().hex}"
        self.publish_url = reverse("releases:api_publish")
        self.platform = AuxPlatform.objects.create(name="WordPress")
        self.core_type = AuxModuleType.objects.create(name="Core")
        self.module = Module.objects.create(
            name="VETTRYX WP Core",
            platform=self.platform,
            module_type=self.core_type,
            slug="vettryx-wp-core",
        )

    def test_publish_rejects_missing_or_invalid_token(self):
        with override_settings(VETTRYX_CI_PUBLISH_TOKEN=self.ci_token):
            pkg = SimpleUploadedFile("wp-1.0.0.zip", b"PK\x03\x04zip-data")

            # Sem header Authorization -> 401
            resp_no_auth = self.client.post(
                self.publish_url,
                data={"module_slug": "vettryx-wp-core", "version": "1.0.0", "package_file": pkg},
                format="multipart",
            )
            self.assertEqual(resp_no_auth.status_code, status.HTTP_401_UNAUTHORIZED)

            # Token errado -> 401
            pkg2 = SimpleUploadedFile("wp-1.0.0.zip", b"PK\x03\x04zip-data")
            resp_bad_token = self.client.post(
                self.publish_url,
                data={"module_slug": "vettryx-wp-core", "version": "1.0.0", "package_file": pkg2},
                format="multipart",
                HTTP_AUTHORIZATION="Bearer token-invalido",
            )
            self.assertEqual(resp_bad_token.status_code, status.HTTP_401_UNAUTHORIZED)

    @override_settings(VETTRYX_CI_PUBLISH_TOKEN="")
    def test_publish_rejects_when_server_token_not_configured(self):
        pkg = SimpleUploadedFile("wp-1.0.0.zip", b"PK\x03\x04zip-data")
        resp = self.client.post(
            self.publish_url,
            data={"module_slug": "vettryx-wp-core", "version": "1.0.0", "package_file": pkg},
            format="multipart",
            HTTP_AUTHORIZATION=f"Bearer {self.ci_token}",
        )
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_publish_creates_validates_conflicts_and_overwrites_release(self):
        with override_settings(VETTRYX_CI_PUBLISH_TOKEN=self.ci_token):
            auth = f"Bearer {self.ci_token}"
            v1_bytes = b"PK\x03\x04release-ci-v1.0.0"
            expected_v1_hash = hashlib.sha256(v1_bytes).hexdigest()

            # 1. Publicação válida -> 201 Created com SHA-256 correto
            resp_create = self.client.post(
                self.publish_url,
                data={
                    "module_slug": "vettryx-wp-core",
                    "version": "1.0.0",
                    "channel": "stable",
                    "release_notes": "- Primeiro release automático via CI",
                    "min_platform_version": "WP 6.5 / PHP 8.2",
                    "package_file": SimpleUploadedFile("vettryx-wp-core-1.0.0.zip", v1_bytes),
                },
                format="multipart",
                HTTP_AUTHORIZATION=auth,
            )
            self.assertEqual(resp_create.status_code, status.HTTP_201_CREATED)
            self.assertEqual(resp_create.data["module_slug"], "vettryx-wp-core")
            self.assertEqual(resp_create.data["version"], "1.0.0")
            self.assertEqual(resp_create.data["channel"], "stable")
            self.assertEqual(resp_create.data["sha256"], expected_v1_hash)
            self.assertEqual(resp_create.data["file_size"], len(v1_bytes))
            self.assertTrue(resp_create.data["is_active"])

            # 2. SemVer inválido -> 400 Bad Request
            resp_bad_ver = self.client.post(
                self.publish_url,
                data={
                    "module_slug": "vettryx-wp-core",
                    "version": "v1.0-invalida",
                    "package_file": SimpleUploadedFile("bad.zip", b"zip"),
                },
                format="multipart",
                HTTP_AUTHORIZATION=auth,
            )
            self.assertEqual(resp_bad_ver.status_code, status.HTTP_400_BAD_REQUEST)

            # 3. Módulo inexistente -> 404 Not Found
            resp_missing_mod = self.client.post(
                self.publish_url,
                data={
                    "module_slug": "modulo-que-nao-existe",
                    "version": "1.0.0",
                    "package_file": SimpleUploadedFile("ok.zip", b"zip"),
                },
                format="multipart",
                HTTP_AUTHORIZATION=auth,
            )
            self.assertEqual(resp_missing_mod.status_code, status.HTTP_404_NOT_FOUND)

            # 4. Duplicata sem overwrite -> 409 Conflict
            resp_conflict = self.client.post(
                self.publish_url,
                data={
                    "module_slug": "vettryx-wp-core",
                    "version": "1.0.0",
                    "package_file": SimpleUploadedFile("dup.zip", b"dup-bytes"),
                },
                format="multipart",
                HTTP_AUTHORIZATION=auth,
            )
            self.assertEqual(resp_conflict.status_code, status.HTTP_409_CONFLICT)

            # 5. Duplicata com overwrite=true -> 200 OK e recalcula SHA-256
            v1_new_bytes = b"PK\x03\x04release-ci-v1.0.0-rebuilt-overwrite"
            expected_new_hash = hashlib.sha256(v1_new_bytes).hexdigest()
            resp_overwrite = self.client.post(
                self.publish_url,
                data={
                    "module_slug": "vettryx-wp-core",
                    "version": "1.0.0",
                    "changelog": "- Pacote republicado com hotfix",
                    "overwrite": "true",
                    "repository_url": "https://github.com/vettryx/vettryx-wp-core",
                    "tech_stack": '{"language": "PHP 8.3", "framework": "WordPress 6.7"}',
                    "dependencies_health": (
                        '[{"name": "monolog/monolog", "current": "3.5.0", '
                        '"latest": "3.7.0", "outdated": true}]'
                    ),
                    "package_file": SimpleUploadedFile("vettryx-wp-core-1.0.0.zip", v1_new_bytes),
                },
                format="multipart",
                HTTP_AUTHORIZATION=auth,
            )
            self.assertEqual(resp_overwrite.status_code, status.HTTP_200_OK)
            self.assertEqual(resp_overwrite.data["sha256"], expected_new_hash)
            self.assertEqual(resp_overwrite.data["file_size"], len(v1_new_bytes))
            self.assertEqual(Release.objects.count(), 1)
            self.module.refresh_from_db()
            self.assertEqual(self.module.repository_url, "https://github.com/vettryx/vettryx-wp-core")
            self.assertEqual(self.module.tech_stack["language"], "PHP 8.3")
            self.assertEqual(self.module.outdated_libraries_count, 1)
            self.assertIsNotNone(self.module.metadata_synced_at)
            rel = Release.objects.get()
            self.assertEqual(rel.sha256, expected_new_hash)
            self.assertIn("hotfix", rel.changelog)


class ReleaseNotesRenderFilterTests(TempMediaMixin, TestCase):
    """Cobre conversão segura de Markdown para HTML nas notas de release e proteção XSS."""

    def test_render_release_notes_converts_markdown_and_blocks_xss(self):
        md_text = (
            "### Novidades\n"
            "#### Subseção\n"
            "- Suporte a **negrito**, `codigo_inline` e [Docs](https://vettryx.com.br)\n"
            "* Outro item com `<script>alert(1)</script>`\n"
            "> Nota importante\n"
            "Texto com <script>alert('xss')</script> e <img src=x onerror=alert(1)> "
            "e [link ruim](javascript:alert(1))"
        )
        rendered = str(render_release_notes(md_text))

        self.assertIn('<h3 class="ui-md-h3">Novidades</h3>', rendered)
        self.assertIn('<h4 class="ui-md-h4">Subseção</h4>', rendered)
        self.assertIn('<ul class="ui-md-list">', rendered)
        self.assertIn("<strong>negrito</strong>", rendered)
        self.assertIn('<code class="ui-md-code">codigo_inline</code>', rendered)
        self.assertInHTML(
            '<a href="https://vettryx.com.br" target="_blank" rel="noopener noreferrer" class="ui-md-link">Docs</a>',
            rendered,
        )
        self.assertIn('<blockquote class="ui-md-quote">Nota importante</blockquote>', rendered)

        # Nenhum style inline e nenhuma tag/link XSS executável
        self.assertNotIn("style=", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertNotIn("<img ", rendered)
        self.assertNotIn('href="javascript:', rendered)
        self.assertIn("&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;", rendered)

        inline_html = str(
            render_release_inline("Texto **seguro** com `cmd` e <script>x</script>")
        )
        self.assertIn("<strong>seguro</strong>", inline_html)
        self.assertIn('<code class="ui-md-code">cmd</code>', inline_html)
        self.assertNotIn("<script>", inline_html)

    def test_module_and_release_detail_views_render_markdown_release_notes(self):
        staff_user = User.objects.create_user(username="rel_md_staff", is_staff=True)
        self.client.force_login(staff_user)

        platform = AuxPlatform.objects.create(name="WordPress")
        mod_type = AuxModuleType.objects.create(name="Core")
        module = Module.objects.create(
            name="VETTRYX WP Core",
            platform=platform,
            module_type=mod_type,
            slug="vettryx-wp-core-md",
        )
        release = Release.objects.create(
            module=module,
            version="1.4.0",
            channel=Release.Channel.STABLE,
            changelog="### Correções\n- Ajuste com **segurança** e `nonce`.\n<script>alert(1)</script>",
            package_file=SimpleUploadedFile("core-1.4.0.zip", b"PK\x03\x04zip"),
            is_published=True,
        )

        rel_resp = self.client.get(reverse("releases_web:detail", args=[release.pk]))
        self.assertEqual(rel_resp.status_code, status.HTTP_200_OK)
        self.assertContains(rel_resp, '<h3 class="ui-md-h3">Correções</h3>')
        self.assertContains(rel_resp, "<strong>segurança</strong>")
        self.assertContains(rel_resp, '<code class="ui-md-code">nonce</code>')
        self.assertNotContains(rel_resp, "<script>alert(1)</script>")

        mod_resp = self.client.get(reverse("modules:detail", args=[module.pk]))
        self.assertEqual(mod_resp.status_code, status.HTTP_200_OK)
        self.assertContains(mod_resp, '<h3 class="ui-md-h3">Correções</h3>')
        self.assertContains(mod_resp, "<strong>segurança</strong>")
        self.assertNotContains(mod_resp, "<script>alert(1)</script>")
