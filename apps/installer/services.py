"""
==============================================================================
Módulo: Serviços do Instalador (Installer Services)
Caminho: apps/installer/services.py
==============================================================================

Contém a lógica de detecção de estado de instalação, verificação de requisitos,
teste isolado de conexão com banco e provisionamento ponta a ponta da instância.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

import django
from common.models import BrandTheme
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.utils import get_random_secret_key
from django.db import DatabaseError, OperationalError, ProgrammingError, connections
from django.db.utils import load_backend
from django.utils import timezone

from vettryx_hub.instance_config import (
    build_database_config,
    load_instance_config,
    save_instance_config,
)

logger = logging.getLogger(__name__)

MIN_PYTHON_VERSION = (3, 14)


def is_instance_installed() -> bool:
    """
    Determina se a instância já está instalada e pronta para operação:
      1. `SETUP_WIZARD_BYPASS=True` -> instalada (usado por padrão na suíte de testes).
      2. Se `config/instance.json` existir -> respeita `installed is True`.
      3. Retrocompatibilidade (sem `instance.json`): considera instalada se já
         existir ao menos um superusuário ativo no banco atual.
    """
    if getattr(settings, "SETUP_WIZARD_BYPASS", False):
        return True

    config_path = Path(settings.INSTANCE_CONFIG_PATH)
    if config_path.exists():
        cfg = load_instance_config(config_path)
        return bool(cfg and cfg.get("installed") is True)

    try:
        user_model = get_user_model()
        return user_model.objects.filter(is_superuser=True, is_active=True).exists()
    except (OperationalError, ProgrammingError, DatabaseError):
        return False


def _is_directory_writable(directory: Path) -> bool:
    """Verifica permissão real de escrita criando e removendo um arquivo temporário."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        fd, probe_name = tempfile.mkstemp(prefix=".write_probe_", dir=str(directory))
        os.close(fd)
        Path(probe_name).unlink(missing_ok=True)
    except OSError:
        return False
    return True


def _is_module_available(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def check_environment_requirements() -> dict[str, Any]:
    """Executa verificações de ambiente para o Passo 1 do Setup Wizard."""
    py_ok = sys.version_info >= MIN_PYTHON_VERSION
    config_dir = Path(settings.INSTANCE_CONFIG_PATH).parent
    media_dir = Path(settings.MEDIA_ROOT)

    config_writable = _is_directory_writable(config_dir)
    media_writable = _is_directory_writable(media_dir)

    has_sqlite = _is_module_available("sqlite3")
    has_postgres = _is_module_available("psycopg")
    has_mysql = _is_module_available("MySQLdb")

    checks = [
        {
            "label": "Versão do Python",
            "detail": f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} (mínimo 3.14)",
            "status": "ok" if py_ok else "error",
            "required": True,
        },
        {
            "label": "Framework Django",
            "detail": f"Django {django.get_version()}",
            "status": "ok",
            "required": True,
        },
        {
            "label": "Permissão de escrita em config/",
            "detail": str(config_dir) if config_writable else f"Sem permissão de escrita em {config_dir}",
            "status": "ok" if config_writable else "error",
            "required": True,
        },
        {
            "label": "Permissão de escrita em media/",
            "detail": str(media_dir) if media_writable else f"Sem permissão de escrita em {media_dir}",
            "status": "ok" if media_writable else "warning",
            "required": False,
        },
        {
            "label": "Driver SQLite (sqlite3)",
            "detail": "Disponível (nativo)" if has_sqlite else "Indisponível",
            "status": "ok" if has_sqlite else "warning",
            "required": False,
        },
        {
            "label": "Driver PostgreSQL (psycopg)",
            "detail": "Disponível" if has_postgres else "Não instalado (opcional)",
            "status": "ok" if has_postgres else "warning",
            "required": False,
        },
        {
            "label": "Driver MySQL / MariaDB (MySQLdb)",
            "detail": "Disponível" if has_mysql else "Não instalado (opcional)",
            "status": "ok" if has_mysql else "warning",
            "required": False,
        },
    ]

    can_proceed = all(item["status"] != "error" for item in checks)
    return {"checks": checks, "can_proceed": can_proceed}


def _complete_django_db_settings(db_settings: dict[str, Any]) -> dict[str, Any]:
    """Preenche chaves padrão esperadas internamente pelo DatabaseWrapper do Django."""
    merged = {
        "ATOMIC_REQUESTS": False,
        "AUTOCOMMIT": True,
        "CONN_MAX_AGE": 0,
        "CONN_HEALTH_CHECKS": False,
        "OPTIONS": {},
        "TIME_ZONE": None,
        "USER": "",
        "PASSWORD": "",
        "HOST": "",
        "PORT": "",
        "TEST": {
            "CHARSET": None,
            "COLLATION": None,
            "MIGRATE": True,
            "MIRROR": None,
            "NAME": None,
        },
    }
    merged.update(db_settings)
    return merged


def _test_sqlite_connection(raw_path: str) -> tuple[bool, str]:
    """Valida acesso e leitura em arquivo SQLite sem deixar arquivos residuais."""
    if raw_path != ":memory:":
        db_path = Path(raw_path)
        if db_path.is_dir():
            return False, "O caminho informado aponta para um diretório, não para um arquivo SQLite."
        if not db_path.parent.exists():
            return False, f"Diretório pai inexistente: {db_path.parent}"
        existed_before = db_path.exists()
    else:
        db_path = None
        existed_before = True

    conn = None
    try:
        conn = sqlite3.connect(raw_path, timeout=5)
        conn.execute("SELECT 1").fetchone()
    except sqlite3.Error as exc:
        return False, f"Falha ao abrir banco SQLite: {exc}"
    finally:
        if conn is not None:
            conn.close()
        if db_path is not None and not existed_before and db_path.exists():
            db_path.unlink(missing_ok=True)

    return True, "Conexão SQLite validada com sucesso."


def test_database_connection(
    db_cfg: dict[str, Any],
    base_dir: Path | None = None,
) -> tuple[bool, str]:
    """
    Testa a conexão com o banco informado sem alterar a conexão ativa do Django
    e sem gravar `config/instance.json`.
    """
    try:
        db_settings = build_database_config(db_cfg, base_dir or settings.BASE_DIR)
    except ValueError as exc:
        return False, str(exc)

    engine_name = db_settings["ENGINE"]
    if engine_name == "django.db.backends.sqlite3":
        return _test_sqlite_connection(str(db_settings["NAME"]))

    wrapper = None
    try:
        backend = load_backend(engine_name)
        wrapper = backend.DatabaseWrapper(
            _complete_django_db_settings(db_settings),
            alias="_setup_probe",
        )
        wrapper.ensure_connection()
        with wrapper.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception as exc:
        return False, f"Falha ao conectar no banco de dados: {exc}"
    finally:
        if wrapper is not None:
            wrapper.close()

    return True, "Conexão com o banco de dados estabelecida com sucesso."


def reconfigure_default_database(db_settings: dict[str, Any]) -> None:
    """Atualiza a conexão `default` do Django em runtime com segurança."""
    full_settings = _complete_django_db_settings(db_settings)
    connections.close_all()
    settings.DATABASES["default"] = full_settings
    connections.databases["default"] = full_settings
    if hasattr(connections._connections, "default"):
        delattr(connections._connections, "default")


def provision_instance(
    *,
    database_cfg: dict[str, Any],
    branding_cfg: dict[str, Any],
    admin_cfg: dict[str, Any],
    config_path: Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Executa o provisionamento completo da instância VETTRYX Hub:
      1. Reconfigura o banco `default` em runtime.
      2. Executa `migrate` internamente.
      3. Cria/atualiza o superusuário administrador.
      4. Cria/atualiza o `BrandTheme` ativo.
      5. Executa `collectstatic` em produção (fora de testes, com fallback seguro).
      6. Grava `config/instance.json` atomicamente com `installed: true`.
    """
    resolved_base_dir = Path(base_dir or settings.BASE_DIR)
    resolved_config_path = Path(config_path or settings.INSTANCE_CONFIG_PATH)

    db_settings = build_database_config(database_cfg, resolved_base_dir)
    reconfigure_default_database(db_settings)

    # 1. Migrations
    call_command("migrate", interactive=False, verbosity=0)

    # 2. Superusuário administrador
    user_model = get_user_model()
    username = admin_cfg["username"].strip()
    email = (admin_cfg.get("email") or "").strip()
    password = admin_cfg["password"]

    existing_user = user_model.objects.filter(username=username).first()
    if existing_user is not None:
        existing_user.email = email
        existing_user.is_staff = True
        existing_user.is_superuser = True
        existing_user.is_active = True
        existing_user.set_password(password)
        existing_user.save()
    else:
        user_model.objects.create_superuser(
            username=username,
            email=email,
            password=password,
        )

    # 3. Identidade Visual (BrandTheme legado + vettryx-ui-core)
    theme = BrandTheme.objects.filter(is_active=True).first() or BrandTheme()
    theme.brand_name = branding_cfg["brand_name"].strip()
    theme.primary_color = branding_cfg["primary_color"].strip().upper()
    theme.accent_color = branding_cfg["accent_color"].strip().upper()
    theme.secondary_color = branding_cfg["secondary_color"].strip().upper()
    theme.surface_color = branding_cfg["surface_color"].strip().upper()
    theme.muted_color = branding_cfg["muted_color"].strip().upper()
    theme.default_mode = branding_cfg["default_mode"]
    theme.is_active = True
    theme.save()

    from vettryx_ui_core.models import BrandTheme as UIBrandTheme  # noqa: PLC0415

    ui_theme = UIBrandTheme.objects.filter(is_active=True).first() or UIBrandTheme()
    ui_theme.name = theme.brand_name
    ui_theme.default_mode = theme.default_mode
    ui_theme.palette = [
        theme.primary_color,
        theme.accent_color,
        theme.secondary_color,
        theme.surface_color,
        theme.muted_color,
    ]
    ui_theme.is_active = True
    ui_theme.save()

    # 4. collectstatic somente em produção fora de testes
    if not settings.DEBUG and not getattr(settings, "TESTING", False):
        try:
            call_command("collectstatic", interactive=False, clear=False, verbosity=0)
        except Exception as exc:
            logger.warning("Falha não-bloqueante ao executar collectstatic no setup: %s", exc)

    # 5. Gravação atômica de config/instance.json
    allowed_hosts = branding_cfg.get("allowed_hosts") or ["127.0.0.1", "localhost"]
    if isinstance(allowed_hosts, str):
        allowed_hosts = [h.strip() for h in allowed_hosts.split(",") if h.strip()]

    instance_payload: dict[str, Any] = {
        "installed": True,
        "installed_at": timezone.now().isoformat(),
        "secret_key": get_random_secret_key(),
        "allowed_hosts": allowed_hosts,
        "debug": bool(settings.DEBUG),
        "database": {
            "engine": str(database_cfg.get("engine") or "sqlite").strip().lower(),
            "name": str(database_cfg.get("name") or "").strip(),
            "user": str(database_cfg.get("user") or "").strip(),
            "password": str(database_cfg.get("password") or ""),
            "host": str(database_cfg.get("host") or "").strip(),
            "port": str(database_cfg.get("port") or "").strip(),
        },
    }
    save_instance_config(instance_payload, resolved_config_path)

    # Atualiza settings em memória para consistência imediata
    settings.ALLOWED_HOSTS = list(allowed_hosts)
    return instance_payload
