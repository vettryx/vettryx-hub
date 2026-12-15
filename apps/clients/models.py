"""
==============================================================================
Módulo: Modelos de Clientes (Clients Models)
Caminho: apps/clients/models.py
==============================================================================

Define a entidade central de clientes (Customer) da VETTRYX Tech,
incluindo seus dados de faturamento e contatos.
"""

import re
import unicodedata

from common.models import ContactBase, IdleBase, NoteBase
from django.contrib import admin
from django.db import models, transaction
from django.db.models import Q

CPF_LENGTH = 11
CNPJ_LENGTH = 14
CEP_LENGTH = 8


def _format_brazilian_doc(digits: str) -> str:
    clean = re.sub(r"[^0-9]", "", digits or "")
    if len(clean) == CPF_LENGTH:
        return f"{clean[:3]}.{clean[3:6]}.{clean[6:9]}-{clean[9:]}"
    if len(clean) == CNPJ_LENGTH:
        return f"{clean[:2]}.{clean[2:5]}.{clean[5:8]}/{clean[8:12]}-{clean[12:]}"
    return digits or ""


def _format_cep(digits: str) -> str:
    clean = re.sub(r"[^0-9]", "", digits or "")
    if len(clean) == CEP_LENGTH:
        return f"{clean[:5]}-{clean[5:]}"
    return digits or ""


class Client(IdleBase):
    """
    Cadastro Principal de Clientes.
    Tabela: clients
    Herda 'idle' e 'notes' de IdleBase.
    """

    PESSOA_CHOICES = [
        ("F", "Pessoa Física"),
        ("J", "Pessoa Jurídica"),
    ]
    TAX_REGIME_CHOICES = [
        ("Simples Nacional", "Simples Nacional"),
        ("Lucro Presumido", "Lucro Presumido"),
        ("Lucro Real", "Lucro Real"),
        ("MEI", "MEI"),
        ("Pessoa Física", "Pessoa Física"),
    ]

    uid = models.BigIntegerField(
        unique=True,
        editable=False,
        verbose_name="UID (Código Único)",
    )
    name = models.CharField(
        max_length=255,
        verbose_name="Nome / Razão Social",
    )
    fantasy_name = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="Nome Fantasia",
    )
    person_type = models.CharField(
        max_length=1,
        choices=PESSOA_CHOICES,
        default="J",
        verbose_name="Tipo de Pessoa",
    )
    is_international = models.BooleanField(
        default=False,
        verbose_name="Cliente do Exterior",
    )
    country = models.CharField(
        max_length=100,
        blank=True,
        default="Brasil",
        verbose_name="País",
    )
    cpf_cnpj = models.CharField(
        max_length=30,
        blank=True,
        null=True,
        verbose_name="CPF/CNPJ",
    )
    rg_ie = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        verbose_name="RG / Inscrição Estadual",
    )

    # Contato Institucional & Fiscal
    email = models.EmailField(
        blank=True,
        default="",
        verbose_name="E-mail Institucional",
    )
    phone = models.CharField(
        max_length=30,
        blank=True,
        default="",
        verbose_name="Telefone Principal",
    )
    website = models.URLField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Website",
    )
    municipal_registration = models.CharField(
        max_length=30,
        blank=True,
        default="",
        verbose_name="Inscrição Municipal",
    )
    tax_regime = models.CharField(
        max_length=50,
        blank=True,
        default="",
        choices=TAX_REGIME_CHOICES,
        verbose_name="Regime Tributário",
    )

    # Endereço Completo
    cep = models.CharField(
        max_length=20,
        blank=True,
        default="",
        verbose_name="CEP",
    )
    street = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Logradouro",
    )
    number = models.CharField(
        max_length=30,
        blank=True,
        default="",
        verbose_name="Número",
    )
    complement = models.CharField(
        max_length=120,
        blank=True,
        default="",
        verbose_name="Complemento",
    )
    neighborhood = models.CharField(
        max_length=120,
        blank=True,
        default="",
        verbose_name="Bairro",
    )
    city = models.CharField(
        max_length=120,
        blank=True,
        default="",
        verbose_name="Cidade",
    )
    state = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="UF",
    )

    # Representante Legal / Signatário de Contratos
    legal_rep_same_as_client = models.BooleanField(
        default=False,
        verbose_name="Signatário idêntico ao titular (PF)",
    )
    legal_rep_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="Nome do Representante Legal",
    )
    legal_rep_cpf = models.CharField(
        max_length=30,
        blank=True,
        default="",
        verbose_name="CPF do Representante Legal",
    )
    legal_rep_role = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="Cargo / Qualificação",
    )
    legal_rep_email = models.EmailField(
        blank=True,
        default="",
        verbose_name="E-mail do Representante",
    )
    legal_rep_phone = models.CharField(
        max_length=30,
        blank=True,
        default="",
        verbose_name="Telefone do Representante",
    )

    class Meta:
        verbose_name = "Cliente"
        verbose_name_plural = "Clientes"
        db_table = "clients"
        ordering = ["name"]

        constraints = [
            models.UniqueConstraint(
                fields=["cpf_cnpj"],
                condition=Q(cpf_cnpj__isnull=False) & ~Q(cpf_cnpj=""),
                name="unique_cpf_cnpj_not_null",
            )
        ]

    def __str__(self):
        return f"[{self.uid_formatted}] {self.name}"

    def save(self, *args, **kwargs):
        self._normalize_fields()

        if self.uid:
            super().save(*args, **kwargs)
            return

        # Geração sequencial protegida contra condição de corrida (PostgreSQL/MySQL/SQLite)
        with transaction.atomic():
            last_client = (
                Client.objects.select_for_update()
                .order_by("-uid")
                .only("uid")
                .first()
            )
            self.uid = (last_client.uid if last_client else 0) + 1
            super().save(*args, **kwargs)

    def _normalize_regional_fields(self):
        if self.is_international:
            self.country = (self.country or "").strip()
            self.cpf_cnpj = (self.cpf_cnpj or "").strip() or None
            self.cep = (self.cep or "").strip()
            self.state = (self.state or "").strip()
            self.legal_rep_cpf = (self.legal_rep_cpf or "").strip()
            return

        self.country = "Brasil"
        if self.cpf_cnpj:
            self.cpf_cnpj = re.sub(r"[^0-9]", "", self.cpf_cnpj) or None
        if self.cep:
            cleaned_cep = re.sub(r"[^0-9]", "", self.cep)[:CEP_LENGTH]
            self.cep = "" if cleaned_cep == "00000000" else cleaned_cep
        if self.state:
            self.state = self.state.strip().upper()[:2]
        if self.legal_rep_cpf:
            self.legal_rep_cpf = re.sub(r"[^0-9]", "", self.legal_rep_cpf)

    def _normalize_fields(self):
        if self.name:
            normalized = unicodedata.normalize("NFKD", self.name)
            self.name = normalized.encode("ASCII", "ignore").decode("utf-8").strip().upper()
        if self.fantasy_name:
            normalized_fantasy = unicodedata.normalize("NFKD", self.fantasy_name)
            self.fantasy_name = (
                normalized_fantasy.encode("ASCII", "ignore").decode("utf-8").strip().upper()
            )

        self._normalize_regional_fields()

        if self.rg_ie:
            self.rg_ie = re.sub(r"[\.\-\/]", "", self.rg_ie).strip().upper()
        if self.email:
            self.email = self.email.strip().lower()
        if self.legal_rep_email:
            self.legal_rep_email = self.legal_rep_email.strip().lower()
        if self.person_type != "F":
            self.legal_rep_same_as_client = False

    @property
    @admin.display(description="UID", ordering="uid")
    def uid_formatted(self):
        """
        Retorna o UID formatado com no mínimo 6 dígitos e separador (ex: 000.011).
        Ideal para usar em templates e painéis administrativos.
        """
        if not self.uid:
            return "000.000"

        uid_str = f"{self.uid:06d}"
        return f"{uid_str[:-3]}.{uid_str[-3:]}"

    @property
    def full_address(self) -> str:
        """Retorna o endereço completo formatado em linha única."""
        street_part = ", ".join(part for part in (self.street, self.number) if part)
        if self.complement:
            street_part = f"{street_part} ({self.complement})" if street_part else self.complement
        if self.is_international:
            city_state = ", ".join(part for part in (self.city, self.state) if part)
            postal_part = self.cep.strip() if self.cep else ""
            country_part = self.country.strip() if self.country else ""
            return " - ".join(
                part
                for part in (street_part, self.neighborhood, city_state, postal_part, country_part)
                if part
            )
        city_state = "/".join(part for part in (self.city, self.state) if part)
        cep_part = f"CEP {_format_cep(self.cep)}" if self.cep else ""
        return " - ".join(
            part for part in (street_part, self.neighborhood, city_state, cep_part) if part
        )

    def get_document_context(self) -> dict:
        """Retorna dicionário pronto para geração futura de contratos e documentos."""
        country_name = self.country.strip() if self.country else (
            "" if self.is_international else "Brasil"
        )
        doc_display = (
            (self.cpf_cnpj or "")
            if self.is_international
            else _format_brazilian_doc(self.cpf_cnpj or "")
        )
        rep_doc_display = (
            (self.legal_rep_cpf or "")
            if self.is_international
            else _format_brazilian_doc(self.legal_rep_cpf)
        )
        cep_display = (
            (self.cep or "")
            if self.is_international
            else _format_cep(self.cep)
        )
        return {
            "uid": self.uid_formatted,
            "name": self.name,
            "fantasy_name": self.fantasy_name or self.name,
            "person_type": self.get_person_type_display(),
            "is_international": self.is_international,
            "country": country_name,
            "cpf_cnpj": doc_display,
            "rg_ie": self.rg_ie or "",
            "municipal_registration": self.municipal_registration or "",
            "tax_regime": self.tax_regime or "",
            "email": self.email or "",
            "phone": self.phone or "",
            "website": self.website or "",
            "address": {
                "cep": cep_display,
                "street": self.street or "",
                "number": self.number or "",
                "complement": self.complement or "",
                "neighborhood": self.neighborhood or "",
                "city": self.city or "",
                "state": self.state or "",
                "country": country_name,
                "full_line": self.full_address,
            },
            "legal_representative": {
                "same_as_client": self.legal_rep_same_as_client,
                "name": self.legal_rep_name or "",
                "cpf": rep_doc_display,
                "role": self.legal_rep_role or "",
                "email": self.legal_rep_email or "",
                "phone": self.legal_rep_phone or "",
            },
        }


class ClientContact(NoteBase, ContactBase):
    """
    Contatos do Cliente.
    Tabela: clients_contacts
    Herda lógica de formatação de telefone/email de ContactBase.
    """
    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="contacts",
        verbose_name="Cliente"
    )

    class Meta:
        verbose_name = "Contato do Cliente"
        verbose_name_plural = "Contatos dos Clientes"
        db_table = "clients_contacts"
