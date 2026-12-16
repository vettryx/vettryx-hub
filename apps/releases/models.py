"""
==============================================================================
Módulo: Modelos da Central de Releases (Releases Models)
Caminho: apps/releases/models.py
==============================================================================

Gerencia versões publicáveis de módulos/produtos com integridade SHA-256,
comparação semântica (SemVer) e auditoria imutável de downloads por licença.
"""

import hashlib
import re
from pathlib import Path

from common.models import IdleBase
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

SEMVER_PATTERN = r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
SEMVER_RE = re.compile(SEMVER_PATTERN)
SEMVER_VALIDATOR = RegexValidator(
    regex=SEMVER_PATTERN,
    message="Informe uma versão SemVer válida (ex.: 1.0.0 ou 1.2.3-rc.1).",
)

ALLOWED_PACKAGE_EXTENSIONS = (".zip", ".tar.gz", ".tgz")
HASH_CHUNK_SIZE = 65536
BYTES_PER_UNIT = 1024.0


def parse_semver(version: str) -> tuple[int, int, int, int, tuple[tuple[int, int | str], ...]]:
    """
    Converte uma string SemVer em tupla comparável seguindo precedência SemVer 2.0:
      - `1.10.0 > 1.2.0`
      - `1.0.0 > 1.0.0-rc.1 > 1.0.0-beta.2 > 1.0.0-beta.1`
    Levanta ValueError se a string não for uma SemVer válida.
    """
    if not isinstance(version, str):
        raise ValueError("Versão SemVer deve ser uma string.")

    match = SEMVER_RE.fullmatch(version.strip())
    if not match:
        raise ValueError(f"Versão SemVer inválida: '{version}'.")

    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    prerelease = match.group(4)

    if prerelease is None:
        return (major, minor, patch, 1, ())

    parsed_pre: list[tuple[int, int | str]] = []
    for identifier in prerelease.split("."):
        if identifier.isdigit():
            parsed_pre.append((0, int(identifier)))
        else:
            parsed_pre.append((1, identifier.lower()))

    return (major, minor, patch, 0, tuple(parsed_pre))


def validate_package_extension(file_obj) -> None:
    """Valida se o pacote enviado possui extensão permitida (.zip, .tar.gz ou .tgz)."""
    filename = (getattr(file_obj, "name", "") or "").lower()
    if not filename.endswith(ALLOWED_PACKAGE_EXTENSIONS):
        allowed = ", ".join(ALLOWED_PACKAGE_EXTENSIONS)
        raise ValidationError(f"Extensão de pacote não permitida. Use apenas: {allowed}.")


def extract_package_extension(filename: str) -> str:
    """Extrai a extensão preservando extensões compostas como `.tar.gz`."""
    lower_name = (filename or "").lower()
    if lower_name.endswith(".tar.gz"):
        return ".tar.gz"
    return Path(lower_name).suffix


def _compute_file_sha256_and_size(file_field) -> tuple[str, int]:
    """Calcula o hash SHA-256 em chunks e o tamanho real em bytes de um FieldFile."""
    hasher = hashlib.sha256()
    total_size = 0
    already_open = not file_field.closed

    if not already_open:
        file_field.open("rb")

    try:
        file_field.seek(0)
        while True:
            chunk = file_field.read(HASH_CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
            total_size += len(chunk)
        file_field.seek(0)
    finally:
        if not already_open:
            file_field.close()

    return hasher.hexdigest(), total_size


class Release(IdleBase):
    """
    Versão publicável de um módulo/produto com pacote e checksum SHA-256.
    Tabela: releases
    """

    class Channel(models.TextChoices):
        STABLE = "stable", "Estável"
        RC = "rc", "Release Candidate (RC)"
        BETA = "beta", "Beta"

    module = models.ForeignKey(
        "modules.Module",
        on_delete=models.PROTECT,
        related_name="releases",
        verbose_name="Módulo",
    )
    version = models.CharField(
        max_length=50,
        validators=[SEMVER_VALIDATOR],
        verbose_name="Versão (SemVer)",
    )
    channel = models.CharField(
        max_length=20,
        choices=Channel.choices,
        default=Channel.STABLE,
        verbose_name="Canal",
    )
    changelog = models.TextField(blank=True, verbose_name="Changelog")
    package_file = models.FileField(
        upload_to="releases/%Y/%m/",
        validators=[validate_package_extension],
        blank=True,
        null=True,
        verbose_name="Pacote",
    )
    sha256 = models.CharField(
        max_length=64,
        editable=False,
        blank=True,
        verbose_name="Checksum SHA-256",
    )
    file_size = models.PositiveBigIntegerField(
        default=0,
        editable=False,
        verbose_name="Tamanho (bytes)",
    )
    min_platform_version = models.CharField(
        max_length=50,
        blank=True,
        verbose_name="Versão Mínima da Plataforma",
    )
    is_published = models.BooleanField(default=False, verbose_name="Publicado?")
    is_mandatory = models.BooleanField(default=False, verbose_name="Atualização Obrigatória?")
    published_at = models.DateTimeField(null=True, blank=True, verbose_name="Publicado em")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Criado em")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Atualizado em")

    class Meta:
        verbose_name = "Release"
        verbose_name_plural = "Releases"
        db_table = "releases"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["module", "version"],
                name="unique_module_release_version",
            )
        ]

    def __str__(self):
        return f"{self.module.slug} v{self.version} ({self.channel})"

    def save(self, *args, **kwargs):
        if self.version:
            self.version = self.version.strip()

        if self.is_published and self.published_at is None:
            self.published_at = timezone.now()

        if self.package_file and self._needs_hash_recomputation():
            digest, size = _compute_file_sha256_and_size(self.package_file)
            self.sha256 = digest
            self.file_size = size

        super().save(*args, **kwargs)

    def _needs_hash_recomputation(self) -> bool:
        if not getattr(self.package_file, "_committed", True):
            return True
        if not self.sha256:
            return True
        if self.pk is None:
            return True
        previous_name = (
            Release.objects.filter(pk=self.pk).values_list("package_file", flat=True).first()
        )
        return previous_name != self.package_file.name

    @property
    def download_filename(self) -> str:
        if not self.package_file or not self.package_file.name:
            return "—"
        ext = extract_package_extension(self.package_file.name)
        return f"{self.module.slug}-{self.version}{ext}"

    @property
    def formatted_file_size(self) -> str:
        size = float(self.file_size or 0)
        for unit in ("B", "KB", "MB", "GB"):
            if size < BYTES_PER_UNIT or unit == "GB":
                return f"{int(size)} B" if unit == "B" else f"{size:.2f} {unit}"
            size /= BYTES_PER_UNIT
        return f"{int(self.file_size or 0)} B"


class ReleaseDownloadLog(models.Model):
    """
    Registro imutável de auditoria para downloads de pacotes via API M2M.
    Tabela: release_download_logs
    """

    release = models.ForeignKey(
        Release,
        on_delete=models.CASCADE,
        related_name="download_logs",
        verbose_name="Release",
    )
    license = models.ForeignKey(
        "licenses.License",
        on_delete=models.CASCADE,
        related_name="release_downloads",
        verbose_name="Licença",
    )
    ip_address = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name="Endereço IP",
    )
    user_agent = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="User-Agent",
    )
    downloaded_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Baixado em",
    )

    class Meta:
        verbose_name = "Log de Download de Release"
        verbose_name_plural = "Logs de Downloads de Releases"
        db_table = "release_download_logs"
        ordering = ["-downloaded_at"]

    def __str__(self):
        return f"{self.release} -> {self.license.site_url}"
