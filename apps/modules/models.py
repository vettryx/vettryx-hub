"""
==============================================================================
Módulo: Modelos de Módulos (Modules Models)
Caminho: apps/modules/models.py
==============================================================================

Define o catálogo de soluções (plugins/módulos) da VETTRYX Tech que
poderão ser licenciados e ativados nos clientes, separados por plataforma.
"""

from common.models import AuxModuleType, AuxPlatform, IdleBase
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify


def is_core_module_type(module_type: AuxModuleType | None) -> bool:
    """Retorna True se o tipo de módulo representar um Core (nome iniciando com 'core')."""
    if module_type is None or not getattr(module_type, "name", None):
        return False
    return module_type.name.strip().lower().startswith("core")


class Module(IdleBase):
    """
    Catálogo de Soluções (Módulos/Plugins/Sistemas).
    Tabela: modules
    Herda 'idle' e 'notes' de IdleBase.
    """

    name = models.CharField(
        max_length=255,
        unique=True,
        verbose_name="Nome do Módulo",
    )
    platform = models.ForeignKey(
        AuxPlatform,
        on_delete=models.PROTECT,
        verbose_name="Plataforma Alvo",
    )
    module_type = models.ForeignKey(
        AuxModuleType,
        on_delete=models.PROTECT,
        verbose_name="Tipo de Módulo",
    )
    parent_core = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="addons",
        verbose_name="Core Pai",
    )
    slug = models.SlugField(
        max_length=255,
        unique=True,
        verbose_name="Slug (Identificador Único)",
    )

    class Meta:
        verbose_name = "Módulo"
        verbose_name_plural = "Módulos"
        db_table = "modules"
        ordering = ["name"]

    @property
    def is_core(self) -> bool:
        """Indica se este módulo é um sistema/plugin Core (base da hierarquia)."""
        if not self.module_type_id:
            return False
        return is_core_module_type(self.module_type)

    def clean(self):
        super().clean()

        if not self.module_type_id:
            return

        if self.is_core:
            if self.parent_core_id is not None:
                raise ValidationError(
                    {"parent_core": "Módulos do tipo Core não podem possuir um Core Pai."}
                )
            return

        # Regras rígidas para Addons / Extensões
        if self.parent_core_id is None:
            raise ValidationError(
                {"parent_core": "Módulos Addon/Extensão exigem a seleção de um Core Pai."}
            )

        if self.pk is not None and self.parent_core_id == self.pk:
            raise ValidationError(
                {"parent_core": "Um módulo não pode ser Core Pai de si mesmo."}
            )

        if not self.parent_core.is_core:
            raise ValidationError(
                {"parent_core": "O módulo selecionado como Core Pai deve ser do tipo Core."}
            )

        if self.platform_id and self.parent_core.platform_id != self.platform_id:
            raise ValidationError(
                {
                    "parent_core": (
                        "O Core Pai deve pertencer exatamente à mesma plataforma do módulo."
                    )
                }
            )

    def save(self, *args, **kwargs):
        # Gera o slug automaticamente a partir do nome, caso esteja vazio
        if not self.slug and self.name:
            self.slug = slugify(self.name)

        # Garante que o slug sempre seja salvo em letras minúsculas
        if self.slug:
            self.slug = self.slug.lower().strip()

        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.platform.name}] {self.name} ({self.module_type.name})"
