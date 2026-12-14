#!/usr/bin/env python3
# update_packages.py

"""
Atualiza e sincroniza as dependências do projeto VETTRYX Hub usando Poetry.

- Verifica se o Poetry está instalado e acessível.
- Simula a atualização (`poetry update --dry-run`) antes de aplicar mudanças.
- Exporta `requirements.txt` estritamente a partir das dependências de produção
  gerenciadas pelo Poetry (`pyproject.toml` / `poetry.lock`), nunca usando
  `pip freeze` global.
"""

from __future__ import annotations

import shlex
import shutil
import subprocess
import sys
from pathlib import Path

REQUIREMENTS_FILE = Path("requirements.txt")
MIN_SHOW_COLUMNS = 2


def get_poetry_executable() -> str:
    """Obtém o caminho absoluto do executável do Poetry."""
    path = shutil.which("poetry")
    if path is None:
        print("Erro crítico: 'poetry' não encontrado no PATH.")
        sys.exit(1)
    return path


def run_poetry_command(
    executable: str,
    args: list[str],
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Executa um comando do Poetry de forma encapsulada."""
    try:
        return subprocess.run(
            [executable, *args],
            capture_output=True,
            text=True,
            check=check,
            shell=False,
        )
    except subprocess.CalledProcessError as e:
        cmd_str = shlex.join([executable, *args])
        print(f"Erro ao executar comando: {cmd_str}")
        details = e.stderr or e.stdout or ""
        if details:
            print(f"Detalhes:\n{details}")
        sys.exit(1)


def _export_via_poetry_plugin(executable: str, path: Path) -> bool:
    """Tenta exportar usando `poetry export` caso o plugin esteja instalado."""
    result = run_poetry_command(
        executable,
        [
            "export",
            "--format",
            "requirements.txt",
            "--without-hashes",
            "--only",
            "main",
            "--output",
            str(path),
        ],
        check=False,
    )
    return result.returncode == 0


def _export_via_poetry_show(executable: str, path: Path) -> None:
    """
    Exporta apenas o grupo `main` resolvido no `poetry.lock` usando
    `poetry show --only main --no-ansi`, sem depender de `pip freeze`.
    """
    result = run_poetry_command(executable, ["show", "--only", "main", "--no-ansi"])
    requirements: list[str] = []

    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= MIN_SHOW_COLUMNS:
            pkg_name, pkg_version = parts[0], parts[1]
            requirements.append(f"{pkg_name}=={pkg_version}")

    requirements.sort(key=str.lower)
    header = [
        "# Dependências de produção sincronizadas via Poetry (pyproject.toml / poetry.lock)",
        "# Não editar manualmente nem gerar com `pip freeze` global.",
    ]
    path.write_text("\n".join([*header, *requirements]) + "\n", encoding="utf-8")


def export_requirements(executable: str, path: Path = REQUIREMENTS_FILE) -> None:
    """Gera o requirements.txt estritamente a partir do ambiente gerenciado pelo Poetry."""
    if _export_via_poetry_plugin(executable, path):
        print(f"{path.name} exportado via `poetry export --only main`.")
        return

    _export_via_poetry_show(executable, path)
    print(f"{path.name} sincronizado via `poetry show --only main`.")


def update_packages() -> None:
    """Simula/aplica atualizações via Poetry e sincroniza o requirements.txt."""
    print("--- Verificando dependências do projeto VETTRYX Hub ---")

    poetry_exe = get_poetry_executable()

    print("Simulando atualização para verificar viabilidade...")
    simulation = run_poetry_command(poetry_exe, ["update", "--dry-run"], check=False)
    simulation_output = simulation.stdout

    if (
        "No dependencies to install or update" in simulation_output
        or "0 installs, 0 updates" in simulation_output
    ):
        print("\nTudo limpo! Nenhuma atualização pendente.")
        print("Sincronizando requirements.txt a partir do Poetry...")
        export_requirements(poetry_exe)
        print("Processo concluído.")
        return

    print("\nAtualizações disponíveis e viáveis encontradas:")
    print(simulation_output.strip())
    print("-" * 40)

    confirm = input("Deseja aplicar essas atualizações? (s/n): ").strip().lower()
    if confirm != "s":
        print("Cancelado.")
        return

    print("\nIniciando atualização real...")
    run_poetry_command(poetry_exe, ["update"])

    print("\nSincronizando requirements.txt (apenas produção)...")
    export_requirements(poetry_exe)

    print("\nProcesso concluído com sucesso!")


if __name__ == "__main__":
    update_packages()
