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
from django.core.exceptions import ValidationError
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
        verbose_name="UUID da Licença",
    )
    api_key = models.UUIDField(
        default=uuid4,
        unique=True,
        editable=False,
        db_index=True,
        verbose_name="Chave de API",
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        related_name="licenses",
        verbose_name="Cliente",
    )
    core_module = models.ForeignKey(
        Module,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="core_licenses",
        verbose_name="Core / Sistema Base",
    )
    site_url = models.URLField(
        max_length=255,
        verbose_name="URL do Site",
    )
    expiration_date = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="Data de Expiração",
    )
    last_seen_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Último Sinal (Heartbeat)",
    )
    installed_version = models.CharField(
        max_length=50,
        blank=True,
        verbose_name="Versão Instalada",
    )
    platform_version = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Versão da Plataforma",
    )
    environment = models.CharField(
        max_length=20,
        choices=Environment.choices,
        default=Environment.PRODUCTION,
        verbose_name="Ambiente",
    )

    class Meta:
        verbose_name = "Licença"
        verbose_name_plural = "Licenças"
        db_table = "licenses"
        ordering = ["client", "site_url"]

    def __str__(self):
        return f"{self.site_url} - {self.client.name}"

    def clean(self):
        super().clean()
        if not self.core_module_id:
            return

        if not self.core_module.is_core:
            raise ValidationError(
                {"core_module": "O Core / Sistema Base da licença deve ser um módulo do tipo Core."}
            )

        if self.pk and License.objects.filter(pk=self.pk).exists():
            incompatible_exists = (
                self.permissions.filter(is_enabled=True, idle=False)
                .exclude(
                    models.Q(module_id=self.core_module_id)
                    | models.Q(
                        module__parent_core_id=self.core_module_id,
                        module__platform_id=self.core_module.platform_id,
                    )
                )
                .exists()
            )
            if incompatible_exists:
                raise ValidationError(
                    {
                        "core_module": (
                            "Não é possível alterar o Core Base enquanto houver módulos "
                            "incompatíveis habilitados nesta licença."
                        )
                    }
                )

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
        verbose_name="ID da Permissão",
    )
    license = models.ForeignKey(
        License,
        on_delete=models.CASCADE,
        related_name="permissions",
        verbose_name="Licença",
    )
    module = models.ForeignKey(
        Module,
        on_delete=models.CASCADE,
        related_name="licenses_permissions",
        verbose_name="Módulo",
    )
    is_enabled = models.BooleanField(
        default=True,
        verbose_name="Habilitado?",
    )

    class Meta:
        verbose_name = "Permissão de Módulo"
        verbose_name_plural = "Permissões de Módulos"
        db_table = "license_module_permission"
        constraints = [
            models.UniqueConstraint(
                fields=["license", "module"],
                name="unique_license_module",
            )
        ]

    def __str__(self):
        status = "Ativo" if self.is_enabled else "Inativo"
        return f"[{status}] {self.module.name} para {self.license.site_url}"

    def _validate_compatibility_with_license(self) -> None:
        """Trava 1: proíbe misturar módulos de Cores ou plataformas diferentes na licença."""
        if self.license.core_module_id:
            core = self.license.core_module
            if self.module_id == core.pk:
                return
            if self.module.parent_core_id != core.pk or self.module.platform_id != core.platform_id:
                raise ValidationError(
                    {
                        "module": (
                            f"O módulo '{self.module.name}' não pertence ao Core Base "
                            f"'{core.name}' configurado nesta licença."
                        )
                    }
                )
            return

        # Sem core_module explícito: impede mistura com permissões já existentes na licença
        existing_perms = (
            LicenseModulePermission.objects.filter(
                license_id=self.license_id,
                is_enabled=True,
                idle=False,
            )
            .exclude(pk=self.pk)
            .select_related("module", "module__module_type")
        )
        target_core_id = self.module_id if self.module.is_core else self.module.parent_core_id
        for existing in existing_perms:
            if existing.module.platform_id != self.module.platform_id:
                raise ValidationError(
                    {
                        "module": (
                            "Não é permitido misturar módulos de plataformas diferentes "
                            "na mesma licença."
                        )
                    }
                )
            existing_core_id = (
                existing.module_id if existing.module.is_core else existing.module.parent_core_id
            )
            if target_core_id and existing_core_id and target_core_id != existing_core_id:
                raise ValidationError(
                    {
                        "module": (
                            "Não é permitido misturar módulos de Cores diferentes "
                            "na mesma licença."
                        )
                    }
                )

    def _validate_core_not_disabled_with_active_addons(self) -> None:
        """Trava 2b: impede desativar o Core Pai enquanto houver addons filhos ativos."""
        is_deactivating = (not self.is_enabled) or self.idle
        is_license_core = self.module.is_core or (self.module_id == self.license.core_module_id)
        if not (is_deactivating and is_license_core):
            return

        has_active_addons = (
            LicenseModulePermission.objects.filter(
                license_id=self.license_id,
                is_enabled=True,
                idle=False,
                module__parent_core_id=self.module_id,
            )
            .exclude(pk=self.pk)
            .exists()
        )
        if has_active_addons:
            raise ValidationError(
                {
                    "is_enabled": (
                        "Não é possível desativar o Core Pai enquanto houver módulos "
                        "addons filhos habilitados nesta licença."
                    )
                }
            )

    def validate_hierarchy(self) -> None:
        if not self.license_id or not self.module_id:
            return
        self._validate_compatibility_with_license()
        self._validate_core_not_disabled_with_active_addons()

    def clean(self):
        super().clean()
        self.validate_hierarchy()

    def save(self, *args, **kwargs):
        self.validate_hierarchy()
        super().save(*args, **kwargs)

        # Trava 2a: ao habilitar um addon, garante automaticamente o Core Pai habilitado
        if self.is_enabled and not self.idle and not self.module.is_core:
            parent_core = self.module.parent_core or self.license.core_module
            if parent_core is not None and parent_core.pk != self.module_id:
                if self.license.core_module_id is None and parent_core.is_core:
                    self.license.core_module = parent_core
                    self.license.save(update_fields=["core_module"])

                LicenseModulePermission.objects.update_or_create(
                    license=self.license,
                    module=parent_core,
                    defaults={"is_enabled": True, "idle": False},
                )
