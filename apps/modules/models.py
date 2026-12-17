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
from releases.models import SEMVER_VALIDATOR, parse_semver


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
    repository_url = models.URLField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Repositório Git",
    )
    depends_on = models.ManyToManyField(
        "self",
        symmetrical=False,
        blank=True,
        related_name="required_by",
        verbose_name="Depende dos Módulos",
    )
    tech_stack = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Stack & Tecnologias",
    )
    dependencies_health = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Auditoria de Bibliotecas",
    )
    declared_version = models.CharField(
        max_length=50,
        blank=True,
        default="",
        validators=[SEMVER_VALIDATOR],
        verbose_name="Versão Declarada",
        help_text="Versão SemVer reportada pelo CI/CD para módulos sem release própria.",
    )
    metadata_synced_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Última Sincronização Técnica",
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

    @property
    def latest_release(self):
        """Retorna a última Release publicada e ativa ordenada por SemVer."""
        if not self.pk:
            return None
        prefetched = getattr(self, "_prefetched_objects_cache", None)
        if prefetched and "releases" in prefetched:
            published = [
                rel for rel in prefetched["releases"] if rel.is_published and not rel.idle
            ]
        else:
            published = list(self.releases.filter(is_published=True, idle=False))
        if not published:
            return None
        return max(published, key=lambda rel: parse_semver(rel.version))

    @property
    def outdated_libraries_count(self) -> int:
        """Quantidade de bibliotecas marcadas como desatualizadas em `dependencies_health`."""
        if not isinstance(self.dependencies_health, list):
            return 0
        return sum(
            1
            for item in self.dependencies_health
            if isinstance(item, dict) and bool(item.get("outdated"))
        )

    @property
    def monitored_libraries_count(self) -> int:
        """Total de bibliotecas monitoradas em `dependencies_health`."""
        if not isinstance(self.dependencies_health, list):
            return 0
        return sum(1 for item in self.dependencies_health if isinstance(item, dict))

    def validate_depends_on(self, dependencies) -> None:
        """Valida que um módulo não depende de si mesmo e respeita a mesma plataforma."""
        for dep in dependencies:
            if self.pk is not None and dep.pk == self.pk:
                raise ValidationError(
                    {"depends_on": "Um módulo não pode depender de si mesmo."}
                )
            if self.platform_id and dep.platform_id != self.platform_id:
                raise ValidationError(
                    {
                        "depends_on": (
                            f"A dependência '{dep.name}' pertence a outra plataforma. "
                            "Todas as dependências devem pertencer à mesma plataforma do módulo."
                        )
                    }
                )

    def _clean_hierarchy(self) -> None:
        if not self.module_type_id:
            return

        if self.is_core:
            if self.parent_core_id is not None:
                raise ValidationError(
                    {"parent_core": "Módulos do tipo Core não podem possuir um Core Pai."}
                )
            return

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

    def clean(self):
        super().clean()
        self._clean_hierarchy()
        if self.pk is not None:
            self.validate_depends_on(self.depends_on.select_related("platform").all())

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


class ModuleAuditEvent(models.Model):
    """Trilha cronológica imutável de atividades e eventos técnicos de um Módulo."""

    class EventType(models.TextChoices):
        CREATED = "created", "Módulo Criado"
        UPDATED = "updated", "Módulo Atualizado"
        GITHUB_SYNC = "github_sync", "Sincronização GitHub"
        METADATA_SYNC = "metadata_sync", "Auditoria CI/CD"
        RELEASE_PUBLISHED = "release_published", "Release Publicada"
        DEPENDENCY_CHANGED = "dependency_changed", "Dependências Alteradas"

    module = models.ForeignKey(
        Module,
        on_delete=models.CASCADE,
        related_name="audit_events",
        verbose_name="Módulo",
    )
    event_type = models.CharField(
        max_length=30,
        choices=EventType.choices,
        db_index=True,
        verbose_name="Tipo de Evento",
    )
    title = models.CharField(max_length=255, verbose_name="Título")
    details = models.TextField(blank=True, default="", verbose_name="Detalhes")
    actor = models.CharField(
        max_length=150,
        blank=True,
        default="Sistema",
        verbose_name="Autor",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Registrado em")

    class Meta:
        verbose_name = "Evento de Auditoria de Módulo"
        verbose_name_plural = "Eventos de Auditoria de Módulos"
        db_table = "module_audit_events"
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.module.slug} [{self.event_type}] {self.title}"
