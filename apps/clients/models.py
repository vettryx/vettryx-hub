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


class Client(IdleBase):
    """
    Cadastro Principal de Clientes.
    Tabela: clients
    Herda 'idle' e 'notes' de IdleBase.
    """
    PESSOA_CHOICES = [
        ('F', 'Pessoa Física'),
        ('J', 'Pessoa Jurídica'),
    ]

    uid = models.BigIntegerField(
        unique=True,
        editable=False,
        verbose_name="UID (Código Único)"
    )
    name = models.CharField(
        max_length=255,
        verbose_name="Nome / Razão Social"
    )
    fantasy_name = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="Nome Fantasia"
    )
    person_type = models.CharField(
        max_length=1,
        choices=PESSOA_CHOICES,
        default='J',
        verbose_name="Tipo de Pessoa"
    )
    cpf_cnpj = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        verbose_name="CPF/CNPJ"
    )
    rg_ie = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        verbose_name="RG / Inscrição Estadual"
    )

    class Meta:
        verbose_name = "Cliente"
        verbose_name_plural = "Clientes"
        db_table = "clients"
        ordering = ['name']

        constraints = [
            models.UniqueConstraint(
                fields=['cpf_cnpj'],
                condition=Q(cpf_cnpj__isnull=False) & ~Q(cpf_cnpj=""),
                name='unique_cpf_cnpj_not_null'
            )
        ]

    def _normalize_fields(self):
        # Garante que os nomes sejam salvos em caixa alta e sem acentos
        if self.name:
            normalized = unicodedata.normalize("NFKD", self.name)
            clean_name = normalized.encode("ASCII", "ignore").decode("utf-8")
            self.name = clean_name.strip().upper()

        if self.fantasy_name:
            normalized_fantasy = unicodedata.normalize("NFKD", self.fantasy_name)
            clean_fantasy = normalized_fantasy.encode("ASCII", "ignore").decode("utf-8")
            self.fantasy_name = clean_fantasy.strip().upper()

        # Limpeza de CPF/CNPJ (Mantém apenas números)
        if self.cpf_cnpj:
            self.cpf_cnpj = re.sub(r"[^0-9]", "", self.cpf_cnpj)

        # Limpeza de RG/IE (Remove pontos, traços e barras)
        if self.rg_ie:
            self.rg_ie = re.sub(r"[\.\-\/]", "", self.rg_ie).strip().upper()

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

    def __str__(self):
        return f"[{self.uid_formatted}] {self.name}"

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
