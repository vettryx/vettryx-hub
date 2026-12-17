"""
==============================================================================
Módulo: Modelos Comuns (Common Models)
Caminho: apps/common/models.py
==============================================================================

Este módulo contém as classes base abstratas (Mixins) e as tabelas de domínio
auxiliares que formam a fundação do banco de dados e serão herdadas por
outros aplicativos dentro do VETTRYX Hub.
"""

import re
import unicodedata

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import OperationalError, ProgrammingError, models

from common.changelog_data import get_current_version
from common.color_engine import (
    DEFAULT_VETTRYX_PALETTE,
    build_theme_tokens,
    get_default_palette,
    normalize_hex,
    validate_palette,
)

HEX_COLOR_VALIDATOR = RegexValidator(
    regex=r"^#[0-9A-Fa-f]{6}$",
    message="Informe uma cor hexadecimal válida no formato #RRGGBB (ex.: #023047).",
)

DEFAULT_BRAND_THEME = {
    "brand_name": "VETTRYX Hub",
    "primary_color": "#023047",
    "accent_color": "#39E74F",
    "secondary_color": "#00C2FF",
    "surface_color": "#F0F8FF",
    "muted_color": "#64748B",
    "default_mode": "dark",
}


class NoteBase(models.Model):
    """
    Nível 1 (Mixin): Apenas Observações.
    Fornece um campo padrão de observações livre para as tabelas filhas.
    """

    notes = models.TextField(blank=True, null=True, verbose_name="Observações")

    class Meta:
        abstract = True


class IdleBase(NoteBase):
    """
    Nível 2 (Mixin): Observações + Inativo (Idle).
    Herda 'notes' e adiciona a lógica de Soft Delete (Inativação) padrão do sistema.
    """

    SIM_NAO = [
        (False, "Não"),
        (True, "Sim"),
    ]

    idle = models.BooleanField(default=False, verbose_name="Inativo?", choices=SIM_NAO)

    class Meta:
        abstract = True


MAX_BR_LOCAL_PHONE_LENGTH = 11

EMAIL_KEYWORDS = ("email", "e-mail")
PHONE_INTL_KEYWORDS = ("exterior", "internacional", "intl", "ddi")
PHONE_BR_KEYWORDS = ("tel", "fone", "cel", "whatsapp", "wpp", "movel", "fixo", "phone")


def _normalize_text(value: str) -> str:
    """Remove acentos e retorna texto em minúsculas para comparação semântica."""
    normalized = unicodedata.normalize("NFKD", value)
    return normalized.encode("ASCII", "ignore").decode("utf-8").strip().lower()


class AuxContactType(IdleBase):
    """
    Tabela Dominio: Define os meios de contato permitidos no sistema.
    Ex: E-mail, WhatsApp, Telefone Residencial, Telefone Exterior, etc.
    Tabela: aux_contact_type
    """

    class ContactCategory(models.TextChoices):
        EMAIL = "email", "E-mail"
        PHONE_BR = "phone_br", "Telefone (Brasil)"
        PHONE_INTL = "phone_intl", "Telefone Internacional"
        OTHER = "other", "Outro"

    name = models.CharField(max_length=255, unique=True, verbose_name="Nome")
    category = models.CharField(
        max_length=20,
        choices=ContactCategory.choices,
        default=ContactCategory.OTHER,
        verbose_name="Categoria",
    )

    class Meta:
        verbose_name = "Tipo de Contato"
        verbose_name_plural = "Tipos de Contatos"
        db_table = "aux_contact_type"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.category == self.ContactCategory.OTHER and self.name:
            self.category = self.infer_category_from_name(self.name)
        super().save(*args, **kwargs)

    @classmethod
    def infer_category_from_name(cls, name: str) -> str:
        """Infere a categoria semântica a partir do nome sem depender de IDs fixos."""
        normalized_name = _normalize_text(name or "")
        if any(keyword in normalized_name for keyword in EMAIL_KEYWORDS):
            return cls.ContactCategory.EMAIL
        if any(keyword in normalized_name for keyword in PHONE_INTL_KEYWORDS):
            return cls.ContactCategory.PHONE_INTL
        if any(keyword in normalized_name for keyword in PHONE_BR_KEYWORDS):
            return cls.ContactCategory.PHONE_BR
        return cls.ContactCategory.OTHER

    def resolve_category(self) -> str:
        """Retorna a categoria explícita ou infere pelo nome quando definida como OTHER."""
        if self.category and self.category != self.ContactCategory.OTHER:
            return self.category
        return self.infer_category_from_name(self.name)


class AuxModuleType(IdleBase):
    """
    Tabela Dominio: Categoriza os módulos da agência para controle de exibição/upsell.
    Ex: Core, Gratuito, Premium.
    Tabela: aux_modules_types
    """

    name = models.CharField(max_length=255, unique=True, verbose_name="Nome")

    class Meta:
        verbose_name = "Tipo de Módulo"
        verbose_name_plural = "Tipos de Módulos"
        db_table = "aux_modules_types"

    def __str__(self):
        return self.name


class AuxPlatform(IdleBase):
    """
    Tabela Dominio: Define as plataformas/ecossistemas atendidos.
    Ex: WordPress, Windows, Android, Web SaaS.
    Tabela: aux_platforms
    """

    name = models.CharField(max_length=255, unique=True, verbose_name="Nome")

    class Meta:
        verbose_name = "Plataforma"
        verbose_name_plural = "Plataformas"
        db_table = "aux_platforms"

    def __str__(self):
        return self.name


class ContactBase(models.Model):
    """
    Classe Abstrata (Mixin) para Contatos.
    Padroniza a limpeza e formatação automática de telefones e e-mails antes de salvar no banco.
    """

    contact_type = models.ForeignKey(
        AuxContactType, on_delete=models.PROTECT, verbose_name="Tipo de Contato"
    )
    value = models.CharField(max_length=255, verbose_name="Valor (Tel/Email)")

    class Meta:
        abstract = True

    def __str__(self):
        # Utiliza getattr para evitar erro caso a classe filha não implemente um campo 'client'
        return f"{getattr(self, 'client', 'Contato')}: {self.value}"

    def save(self, *args, **kwargs):
        if self.value:
            self.value = self.value.strip()

            category = (
                self.contact_type.resolve_category()
                if self.contact_type_id
                else AuxContactType.ContactCategory.OTHER
            )

            # Normalização de E-mails (sempre minúsculo)
            if category == AuxContactType.ContactCategory.EMAIL:
                self.value = self.value.lower()

            # Formatação de Telefones Brasileiros (Garante DDI +55)
            elif category == AuxContactType.ContactCategory.PHONE_BR:
                numbers = re.sub(r"[^0-9]", "", self.value)
                if numbers:
                    if len(numbers) <= MAX_BR_LOCAL_PHONE_LENGTH:
                        numbers = "55" + numbers
                    self.value = f"+{numbers}"

            # Formatação de Telefones Internacionais (Apenas adiciona o '+')
            elif category == AuxContactType.ContactCategory.PHONE_INTL:
                numbers = re.sub(r"[^0-9]", "", self.value)
                if numbers:
                    self.value = f"+{numbers}"

        super().save(*args, **kwargs)


class BrandTheme(NoteBase):
    """
    Motor de Temas White-Label da instância VETTRYX Hub.
    Armazena tokens de cor (HEX), modo padrão e arquivos de marca (logos/favicon).
    Tabela: brand_themes
    """

    class ThemeMode(models.TextChoices):
        DARK = "dark", "Escuro"
        LIGHT = "light", "Claro"

    brand_name = models.CharField(
        max_length=120,
        default=DEFAULT_BRAND_THEME["brand_name"],
        verbose_name="Nome da Marca",
    )
    primary_color = models.CharField(
        max_length=7,
        default=DEFAULT_BRAND_THEME["primary_color"],
        validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Cor Primária",
    )
    accent_color = models.CharField(
        max_length=7,
        default=DEFAULT_BRAND_THEME["accent_color"],
        validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Cor de Destaque (Accent)",
    )
    secondary_color = models.CharField(
        max_length=7,
        default=DEFAULT_BRAND_THEME["secondary_color"],
        validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Cor Secundária",
    )
    surface_color = models.CharField(
        max_length=7,
        default=DEFAULT_BRAND_THEME["surface_color"],
        validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Cor de Superfície",
    )
    muted_color = models.CharField(
        max_length=7,
        default=DEFAULT_BRAND_THEME["muted_color"],
        validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Cor Neutra (Muted)",
    )
    palette = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Paleta de Cores",
    )
    default_mode = models.CharField(
        max_length=10,
        choices=ThemeMode.choices,
        default=ThemeMode.DARK,
        verbose_name="Modo Padrão",
    )
    logo_light = models.ImageField(
        upload_to="branding/",
        blank=True,
        null=True,
        verbose_name="Logo (Fundos Claros)",
    )
    logo_dark = models.ImageField(
        upload_to="branding/",
        blank=True,
        null=True,
        verbose_name="Logo (Fundos Escuros)",
    )
    favicon = models.ImageField(
        upload_to="branding/",
        blank=True,
        null=True,
        verbose_name="Favicon",
    )
    is_active = models.BooleanField(default=True, verbose_name="Tema Ativo?")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Atualizado em")

    class Meta:
        verbose_name = "Tema da Marca"
        verbose_name_plural = "Temas da Marca"
        db_table = "brand_themes"
        ordering = ["-is_active", "-updated_at"]

    def __str__(self):
        status_label = "Ativo" if self.is_active else "Inativo"
        return f"{self.brand_name} ({status_label})"

    def save(self, *args, **kwargs):
        if not self.palette:
            self.palette = self._palette_from_legacy_fields()
        else:
            self.palette = validate_palette(self.palette)

        tokens = build_theme_tokens(self.palette)
        semantic = tokens["semantic_tokens"]
        self.primary_color = semantic["primary"]
        self.accent_color = semantic["accent"]
        self.secondary_color = semantic["secondary"]
        self.surface_color = semantic["surface"]
        self.muted_color = semantic["muted"]

        super().save(*args, **kwargs)

        if self.is_active:
            BrandTheme.objects.exclude(pk=self.pk).filter(is_active=True).update(
                is_active=False
            )

    def clean(self):
        super().clean()
        try:
            self.palette = validate_palette(self.palette)
        except ValueError as exc:
            raise ValidationError({"palette": str(exc)}) from None

    def _palette_from_legacy_fields(self) -> list[dict[str, str]]:
        """Constrói paleta de 5 cores a partir dos campos legados do registro."""
        legacy_map = (
            ("Primária", "primary", self.primary_color or DEFAULT_BRAND_THEME["primary_color"]),
            ("Destaque", "accent", self.accent_color or DEFAULT_BRAND_THEME["accent_color"]),
            (
                "Secundária",
                "secondary",
                self.secondary_color or DEFAULT_BRAND_THEME["secondary_color"],
            ),
            ("Superfície", "surface", self.surface_color or DEFAULT_BRAND_THEME["surface_color"]),
            ("Neutra", "muted", self.muted_color or DEFAULT_BRAND_THEME["muted_color"]),
        )
        return [
            {"name": name, "role": role, "hex": normalize_hex(hex_val)}
            for name, role, hex_val in legacy_map
        ]

    def get_effective_palette(self) -> list[dict[str, str]]:
        """Retorna a paleta normalizada ativa (ou derivada dos campos legados/padrão)."""
        if self.palette:
            try:
                return validate_palette(self.palette)
            except ValueError:
                pass
        try:
            return self._palette_from_legacy_fields()
        except ValueError:
            return get_default_palette()

    def get_theme_tokens(self) -> dict:
        """Retorna toda a árvore de tokens CSS e variações Office para este tema."""
        return build_theme_tokens(self.get_effective_palette())

    @classmethod
    def get_active(cls) -> BrandTheme:
        """
        Retorna o tema ativo cadastrado no banco ou uma instância padrão em memória
        com a identidade oficial VETTRYX Tech caso não exista registro ativo.
        """
        try:
            active_theme = cls.objects.filter(is_active=True).first()
            if active_theme is not None:
                return active_theme
        except (OperationalError, ProgrammingError):
            pass
        return cls(**DEFAULT_BRAND_THEME, palette=get_default_palette())

    def reset_to_defaults(self, clear_media: bool = False) -> None:
        """Restaura as cores, paleta, nome e modo padrão da VETTRYX Tech."""
        for key, value in DEFAULT_BRAND_THEME.items():
            setattr(self, key, value)
        self.palette = get_default_palette()
        if clear_media:
            self.logo_light = None
            self.logo_dark = None
            self.favicon = None
        self.is_active = True
        self.save()


class DashboardPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    config = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Preferências do painel de {self.user}"


class UserChangelogState(models.Model):
    """
    Controla a última versão do changelog visualizada/confirmada por cada usuário,
    evitando reexibir o pop-up "Novidades da Atualização" após a confirmação.
    Tabela: user_changelog_states
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="changelog_state",
        verbose_name="Usuário",
    )
    last_seen_version = models.CharField(
        max_length=32,
        blank=True,
        default="",
        verbose_name="Última Versão Lida",
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Atualizado em")

    class Meta:
        verbose_name = "Estado de Leitura do Changelog"
        verbose_name_plural = "Estados de Leitura do Changelog"
        db_table = "user_changelog_states"

    def __str__(self):
        return f"{self.user} — v{self.last_seen_version or '0.0.0'}"


def mark_version_as_seen(user, version: str | None = None) -> UserChangelogState:
    """Marca uma versão da plataforma (padrão: versão corrente) como lida pelo usuário."""
    target_version = (version or get_current_version()).strip()
    state, _ = UserChangelogState.objects.update_or_create(
        user=user,
        defaults={"last_seen_version": target_version},
    )
    return state
