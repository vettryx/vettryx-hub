"""
==============================================================================
Módulo: Testes Automatizados do Instalador Gráfico (Installer Tests)
Caminho: apps/installer/tests.py
==============================================================================

Cobre `instance_config`, `SetupRequiredMiddleware` (instalado vs não instalado),
`POST /setup/database/test/` e o fluxo completo ponta a ponta dos 4 passos do
Setup Wizard em ambiente isolado (sem tocar no banco real ou config real).
"""

import copy
import json
import shutil
import tempfile
import uuid
from pathlib import Path

from common.models import BrandTheme
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework import status

from installer.services import is_instance_installed, reconfigure_default_database
from vettryx_hub.instance_config import (
    build_database_config,
    load_instance_config,
    save_instance_config,
)

User = get_user_model()
MIN_SECRET_KEY_LENGTH = 32


class TempInstallerDirMixin:
    """Fornece diretório temporário isolado para INSTANCE_CONFIG_PATH nos testes."""

    def setUp(self):
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="vettryx_installer_test_"))
        self.config_path = self._tmp_dir / "config" / "instance.json"
        self.addCleanup(self._cleanup_tmp_dir)
        super().setUp()

    def _cleanup_tmp_dir(self):
        shutil.rmtree(self._tmp_dir, ignore_errors=True)


class InstanceConfigTests(TempInstallerDirMixin, TestCase):
    """Testa helpers de leitura, gravação atômica e build_database_config."""

    def test_build_database_config_supports_sqlite_postgres_and_mysql(self):
        sqlite_cfg = build_database_config({"engine": "sqlite", "name": "local.sqlite3"}, self._tmp_dir)
        self.assertEqual(sqlite_cfg["ENGINE"], "django.db.backends.sqlite3")
        self.assertEqual(sqlite_cfg["NAME"], str(self._tmp_dir / "local.sqlite3"))

        pg_cfg = build_database_config(
            {"engine": "postgresql", "name": "hub", "user": "pg", "host": "db.internal"},
            self._tmp_dir,
        )
        self.assertEqual(pg_cfg["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(pg_cfg["PORT"], "5432")

        mysql_cfg = build_database_config(
            {"engine": "mysql", "name": "hub", "user": "my", "host": "127.0.0.1"},
            self._tmp_dir,
        )
        self.assertEqual(mysql_cfg["ENGINE"], "django.db.backends.mysql")
        self.assertEqual(mysql_cfg["PORT"], "3306")
        self.assertEqual(mysql_cfg["OPTIONS"]["charset"], "utf8mb4")

        with self.assertRaises(ValueError):
            build_database_config({"engine": "oracle", "name": "x"}, self._tmp_dir)

    def test_save_and_load_instance_config_atomically(self):
        sample = {"installed": True, "allowed_hosts": ["hub.vettryx.com.br"]}
        save_instance_config(sample, self.config_path)
        self.assertTrue(self.config_path.exists())
        self.assertEqual(load_instance_config(self.config_path), sample)


class SetupRequiredMiddlewareTests(TempInstallerDirMixin, TestCase):
    """Testa o comportamento de bloqueio e redirecionamento do middleware."""

    def test_uninstalled_redirects_web_returns_503_for_api_and_allows_setup_and_theme(self):
        with override_settings(
            SETUP_WIZARD_BYPASS=False,
            INSTANCE_CONFIG_PATH=self.config_path,
        ):
            self.assertFalse(is_instance_installed())

            # Rotas web redirecionam para /setup/
            resp_root = self.client.get("/")
            self.assertEqual(resp_root.status_code, status.HTTP_302_FOUND)
            self.assertEqual(resp_root["Location"], "/setup/")

            resp_login = self.client.get(reverse("two_factor:login"))
            self.assertEqual(resp_login.status_code, status.HTTP_302_FOUND)
            self.assertEqual(resp_login["Location"], "/setup/")

            # API retorna 503 Service Unavailable
            resp_api = self.client.get(reverse("licenses:api_sync"))
            self.assertEqual(resp_api.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
            self.assertIn("/setup/", resp_api.json()["detail"])

            # /theme.css e /setup/ continuam acessíveis (200)
            self.assertEqual(
                self.client.get(reverse("common:theme_css")).status_code,
                status.HTTP_200_OK,
            )
            self.assertEqual(
                self.client.get(reverse("installer:step_requirements")).status_code,
                status.HTTP_200_OK,
            )

    def test_installed_blocks_setup_with_404_and_allows_login(self):
        save_instance_config({"installed": True}, self.config_path)

        with override_settings(
            SETUP_WIZARD_BYPASS=False,
            INSTANCE_CONFIG_PATH=self.config_path,
        ):
            self.assertTrue(is_instance_installed())
            self.assertEqual(
                self.client.get(reverse("installer:step_requirements")).status_code,
                status.HTTP_404_NOT_FOUND,
            )
            self.assertEqual(
                self.client.get(reverse("installer:step_database")).status_code,
                status.HTTP_404_NOT_FOUND,
            )
            self.assertEqual(
                self.client.get(reverse("two_factor:login")).status_code,
                status.HTTP_200_OK,
            )

    def test_backward_compatibility_detects_existing_superuser_without_instance_json(self):
        User.objects.create_superuser(username="legacy_admin", email="a@b.com")

        with override_settings(
            SETUP_WIZARD_BYPASS=False,
            INSTANCE_CONFIG_PATH=self.config_path,
        ):
            self.assertTrue(is_instance_installed())
            self.assertEqual(
                self.client.get(reverse("installer:step_requirements")).status_code,
                status.HTTP_404_NOT_FOUND,
            )

        # Se instance.json existir explicitamente com installed=False, o wizard é ativado
        save_instance_config({"installed": False}, self.config_path)
        with override_settings(
            SETUP_WIZARD_BYPASS=False,
            INSTANCE_CONFIG_PATH=self.config_path,
        ):
            self.assertFalse(is_instance_installed())


class SetupDatabaseTestEndpointTests(TempInstallerDirMixin, TestCase):
    """Testa POST /setup/database/test/ com SQLite válido e configurações inválidas."""

    def test_database_probe_valid_and_invalid_configs(self):
        test_url = reverse("installer:database_test")
        sqlite_file = self._tmp_dir / "probe_valid.sqlite3"

        with override_settings(
            SETUP_WIZARD_BYPASS=False,
            INSTANCE_CONFIG_PATH=self.config_path,
        ):
            ok_resp = self.client.post(
                test_url,
                data=json.dumps({"engine": "sqlite", "name": str(sqlite_file)}),
                content_type="application/json",
            )
            self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
            self.assertTrue(ok_resp.json()["ok"])
            # Teste de conexão não deve deixar arquivo residual
            self.assertFalse(sqlite_file.exists())

            bad_path = self._tmp_dir / "nao_existe_dir" / "bad.sqlite3"
            bad_resp = self.client.post(
                test_url,
                data=json.dumps({"engine": "sqlite", "name": str(bad_path)}),
                content_type="application/json",
            )
            self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertFalse(bad_resp.json()["ok"])

            bad_engine_resp = self.client.post(
                test_url,
                data=json.dumps({"engine": "invalid_engine", "name": "x"}),
                content_type="application/json",
            )
            self.assertEqual(bad_engine_resp.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertFalse(bad_engine_resp.json()["ok"])


class SetupWizardE2ETests(TempInstallerDirMixin, TransactionTestCase):
    """Executa ponta a ponta os 4 passos do Setup Wizard com banco SQLite temporário."""

    def test_full_four_step_wizard_provisions_instance_and_locks_setup(self):
        original_db = copy.deepcopy(settings.DATABASES["default"])
        original_hosts = list(settings.ALLOWED_HOSTS)
        target_sqlite = self._tmp_dir / "provisioned.sqlite3"
        admin_secret = f"Vettryx#Setup{uuid.uuid4().hex[:8]}"

        try:
            with override_settings(
                SETUP_WIZARD_BYPASS=False,
                INSTANCE_CONFIG_PATH=self.config_path,
                SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies",
            ):
                # Passo 1 — Requisitos
                step1_get = self.client.get(reverse("installer:step_requirements"))
                self.assertEqual(step1_get.status_code, status.HTTP_200_OK)
                step1_post = self.client.post(reverse("installer:step_requirements"))
                self.assertRedirects(step1_post, reverse("installer:step_database"))

                # Passo 2 — Banco de Dados (SQLite temporário)
                step2_get = self.client.get(reverse("installer:step_database"))
                self.assertEqual(step2_get.status_code, status.HTTP_200_OK)
                step2_post = self.client.post(
                    reverse("installer:step_database"),
                    data={"engine": "sqlite", "name": str(target_sqlite)},
                )
                self.assertRedirects(step2_post, reverse("installer:step_branding"))

                # Passo 3 — Identidade Visual & Hosts
                step3_get = self.client.get(reverse("installer:step_branding"))
                self.assertEqual(step3_get.status_code, status.HTTP_200_OK)
                step3_post = self.client.post(
                    reverse("installer:step_branding"),
                    data={
                        "brand_name": "RN Pinturas Hub",
                        "allowed_hosts": "testserver,127.0.0.1,localhost",
                        "default_mode": "dark",
                        "primary_color": "#102030",
                        "accent_color": "#00FFAA",
                        "secondary_color": "#2288FF",
                        "surface_color": "#F8FAFC",
                        "muted_color": "#475569",
                    },
                )
                self.assertRedirects(step3_post, reverse("installer:step_admin"))

                # Passo 4 — Conta Administrador & Provisionamento
                step4_get = self.client.get(reverse("installer:step_admin"))
                self.assertEqual(step4_get.status_code, status.HTTP_200_OK)
                step4_post = self.client.post(
                    reverse("installer:step_admin"),
                    data={
                        "username": "admin_setup",
                        "email": "admin@rnpinturas.com.br",
                        "password": admin_secret,
                        "password_confirm": admin_secret,
                    },
                )
                self.assertEqual(step4_post.status_code, status.HTTP_302_FOUND)
                self.assertEqual(step4_post["Location"], reverse("two_factor:login"))

                # Verifica gravação de config/instance.json
                saved_cfg = load_instance_config(self.config_path)
                self.assertIsNotNone(saved_cfg)
                self.assertTrue(saved_cfg["installed"])
                self.assertGreaterEqual(len(saved_cfg["secret_key"]), MIN_SECRET_KEY_LENGTH)
                self.assertEqual(saved_cfg["database"]["engine"], "sqlite")
                self.assertTrue(target_sqlite.exists())

                # Verifica migrations + superusuário + BrandTheme no banco provisionado
                admin_user = User.objects.get(username="admin_setup")
                self.assertTrue(admin_user.is_superuser)
                self.assertTrue(admin_user.is_staff)
                self.assertTrue(admin_user.check_password(admin_secret))

                theme = BrandTheme.get_active()
                self.assertEqual(theme.brand_name, "RN Pinturas Hub")
                self.assertEqual(theme.primary_color, "#102030")

                # Após instalação, /setup/ fica bloqueado com 404
                self.assertTrue(is_instance_installed())
                self.assertEqual(
                    self.client.get(reverse("installer:step_requirements")).status_code,
                    status.HTTP_404_NOT_FOUND,
                )
        finally:
            reconfigure_default_database(original_db)
            settings.ALLOWED_HOSTS = original_hosts
