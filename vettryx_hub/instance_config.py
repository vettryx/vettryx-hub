"""
==============================================================================
Módulo: Configuração Gravável da Instância (Instance Config)
Caminho: vettryx_hub/instance_config.py
==============================================================================

Lê, valida e grava atomicamente `config/instance.json` para suportar a
instalação gráfica Zero-Terminal (/setup/) preservando compatibilidade com `.env`.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

SUPPORTED_DB_ENGINES = ("sqlite", "postgresql", "mysql")
DEFAULT_DB_PORTS = {
    "postgresql": "5432",
    "mysql": "3306",
}


def get_default_config_path(base_dir: Path) -> Path:
    return Path(base_dir) / "config" / "instance.json"


def load_instance_config(config_path: Path) -> dict[str, Any] | None:
    """
    Carrega e valida minimamente `config/instance.json`.
    Retorna None caso o arquivo não exista ou não seja um JSON dict válido.
    """
    path = Path(config_path)
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def save_instance_config(data: dict[str, Any], config_path: Path) -> Path:
    """
    Grava `config/instance.json` de forma atômica (arquivo temporário no mesmo
    diretório + `os.replace`) e aplica permissão `0o600` em sistemas POSIX.
    """
    path = Path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=".instance_",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            tmp_file.write(payload)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())

        if os.name == "posix":
            tmp_path.chmod(0o600)

        os.replace(tmp_path, path)

        if os.name == "posix":
            path.chmod(0o600)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    return path


def build_database_config(db_cfg: dict[str, Any], base_dir: Path) -> dict[str, Any]:
    """
    Converte a seção `database` do `instance.json` no dicionário `DATABASES["default"]`
    do Django, suportando SQLite, PostgreSQL e MySQL.
    """
    if not isinstance(db_cfg, dict):
        raise ValueError("Configuração de banco de dados inválida.")

    engine = str(db_cfg.get("engine") or "").strip().lower()
    if engine not in SUPPORTED_DB_ENGINES:
        supported = ", ".join(SUPPORTED_DB_ENGINES)
        raise ValueError(f"Motor de banco não suportado: '{engine}'. Use: {supported}.")

    if engine == "sqlite":
        raw_name = str(db_cfg.get("name") or "").strip()
        if not raw_name:
            raise ValueError("Informe o caminho do arquivo SQLite (ex.: db.sqlite3).")
        if raw_name == ":memory:":
            resolved_name: str | Path = ":memory:"
        else:
            candidate = Path(raw_name)
            resolved_name = (
                str(candidate) if candidate.is_absolute() else str(Path(base_dir) / candidate)
            )
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": resolved_name,
        }

    name = str(db_cfg.get("name") or "").strip()
    user = str(db_cfg.get("user") or "").strip()
    password = str(db_cfg.get("password") or "")
    host = str(db_cfg.get("host") or "").strip()
    port = str(db_cfg.get("port") or DEFAULT_DB_PORTS[engine]).strip()

    if not name or not user or not host:
        raise ValueError(
            "Para PostgreSQL/MySQL, os campos Nome do Banco, Usuário e Host são obrigatórios."
        )

    if engine == "postgresql":
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": name,
            "USER": user,
            "PASSWORD": password,
            "HOST": host,
            "PORT": port,
        }

    return {
        "ENGINE": "django.db.backends.mysql",
        "NAME": name,
        "USER": user,
        "PASSWORD": password,
        "HOST": host,
        "PORT": port,
        "OPTIONS": {
            "charset": "utf8mb4",
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    }
