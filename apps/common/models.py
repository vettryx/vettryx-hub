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

from django.db import models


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
