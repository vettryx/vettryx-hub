"""
==============================================================================
Módulo: Modelos do Portal do Cliente (Portal Models)
Caminho: apps/portal/models.py
==============================================================================

Define o vínculo 1:1 entre um usuário Django (`is_staff=False`) e um `Client`
da VETTRYX Hub, com controle de papel (`owner` / `member`) e soft delete (`idle`).
"""

from common.models import IdleBase
from django.conf import settings
from django.db import models


class ClientUser(IdleBase):
    """
    Perfil de acesso de um cliente ao Portal do Cliente (`/portal/`).
    Tabela: client_portal_users
    """

    class Role(models.TextChoices):
        OWNER = "owner", "Proprietário"
        MEMBER = "member", "Membro"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="client_portal_profile",
        verbose_name="Usuário",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="portal_users",
        verbose_name="Cliente",
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.OWNER,
        verbose_name="Papel no Portal",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Criado em")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Atualizado em")

    class Meta:
        verbose_name = "Usuário do Portal"
        verbose_name_plural = "Usuários do Portal"
        db_table = "client_portal_users"
        ordering = ["client__name", "user__username"]

    def __str__(self):
        return f"{self.user.get_username()} — {self.client.name} ({self.get_role_display()})"

    @property
    def is_access_active(self) -> bool:
        return not self.idle and not self.client.idle
