"""
==============================================================================
Módulo: Modelos de Licenças (Licenses Models)
Caminho: apps/licenses/models.py
==============================================================================

Define a entidade central de Licenciamento do VETTRYX Hub.
Gera e gerencia os UUIDs únicos que autorizam o funcionamento dos
plugins nos sites dos clientes, bem como suas permissões de módulos.
"""

from datetime import timedelta
from uuid import uuid4

from clients.models import Client
from common.models import IdleBase
from django.db import models
from django.utils import timezone
from modules.models import Module

ONLINE_WINDOW_HOURS = 24


class License(IdleBase):
    """
    Registro de Licenças (Sites autorizados).
    Tabela: licenses
    Herda 'idle' e 'notes' de IdleBase.
    """

    class Environment(models.TextChoices):
        PRODUCTION = "production", "Produção"
        STAGING = "staging", "Homologação"
        DEVELOPMENT = "development", "Desenvolvimento"

    uuid = models.UUIDField(
        primary_key=True,
        default=uuid4,
        editable=False,
        verbose_name="UUID da Licença"
    )
    api_key = models.UUIDField(
        default=uuid4,
        unique=True,
        editable=False,
        db_index=True,
        verbose_name="Chave de API"
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        related_name="licenses",
        verbose_name="Cliente"
    )
    site_url = models.URLField(
        max_length=255,
        verbose_name="URL do Site"
    )
    expiration_date = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="Data de Expiração"
    )
    last_seen_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Último Sinal (Heartbeat)"
    )
    installed_version = models.CharField(
        max_length=50,
        blank=True,
        verbose_name="Versão Instalada"
    )
    platform_version = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Versão da Plataforma"
    )
    environment = models.CharField(
        max_length=20,
        choices=Environment.choices,
        default=Environment.PRODUCTION,
        verbose_name="Ambiente"
    )

    class Meta:
        verbose_name = "Licença"
        verbose_name_plural = "Licenças"
        db_table = "licenses"
        ordering = ['client', 'site_url']

    def __str__(self):
        return f"{self.site_url} - {self.client.name}"

    @property
    def is_expired(self) -> bool:
        return bool(self.expiration_date and self.expiration_date < timezone.now())

    @property
    def status(self) -> str:
        if self.idle or self.client.idle:
            return "inactive"
        if self.is_expired:
            return "expired"
        return "active"

    @property
    def connection_status(self) -> str:
        if self.last_seen_at is None:
            return "never"
        if timezone.now() - self.last_seen_at < timedelta(hours=ONLINE_WINDOW_HOURS):
            return "online"
        return "stale"


class LicenseModulePermission(IdleBase):
    """
    Tabela Pivot (N:N): Relacionamento de permissões entre Licenças e Módulos.
    Define quais módulos (Feature Toggles) estão ativos para uma licença.
    Tabela: license_module_permission
    """
    id = models.UUIDField(
        primary_key=True,
        default=uuid4,
        editable=False,
        verbose_name="ID da Permissão"
    )
    license = models.ForeignKey(
        License,
        on_delete=models.CASCADE,
        related_name="permissions",
        verbose_name="Licença"
    )
    module = models.ForeignKey(
        Module,
        on_delete=models.CASCADE,
        related_name="licenses_permissions",
        verbose_name="Módulo"
    )
    is_enabled = models.BooleanField(
        default=True,
        verbose_name="Habilitado?"
    )

    class Meta:
        verbose_name = "Permissão de Módulo"
        verbose_name_plural = "Permissões de Módulos"
        db_table = "license_module_permission"
        constraints = [
            models.UniqueConstraint(
                fields=['license', 'module'],
                name='unique_license_module'
            )
        ]

    def __str__(self):
        status = "Ativo" if self.is_enabled else "Inativo"
        return f"[{status}] {self.module.name} para {self.license.site_url}"
