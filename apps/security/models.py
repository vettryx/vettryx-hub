"""
==============================================================================
Módulo: Modelos de Segurança Avançada (Security Models)
Caminho: apps/security/models.py
==============================================================================

Define credenciais WebAuthn/Passkeys (`WebAuthnCredential`), solicitações de
recuperação com quarentena de segurança (`SecurityRecoveryRequest`) e a trilha
imutável de eventos de segurança da conta (`SecurityAuditLog`).
"""

from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone


class WebAuthnCredential(models.Model):
    """
    Credencial FIDO2 / Passkey registrada para um usuário.
    Armazena `credential_id` e `public_key` em base64url normalizado para
    compatibilidade total entre SQLite, PostgreSQL e MySQL/MariaDB.
    Tabela: security_webauthn_credentials
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="webauthn_credentials",
        verbose_name="Usuário",
    )
    name = models.CharField(
        max_length=100,
        verbose_name="Nome da Chave",
    )
    credential_id = models.CharField(
        max_length=255,
        unique=True,
        verbose_name="ID da Credencial (base64url)",
    )
    public_key = models.TextField(
        verbose_name="Chave Pública (base64url)",
    )
    sign_count = models.PositiveIntegerField(
        default=0,
        verbose_name="Contador de Assinaturas",
    )
    transports = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Transportes Suportados",
    )
    aaguid = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name="AAGUID",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Ativa?",
    )
    last_used_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Último Uso",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Criada em",
    )

    class Meta:
        verbose_name = "Chave de Acesso (Passkey)"
        verbose_name_plural = "Chaves de Acesso (Passkeys)"
        db_table = "security_webauthn_credentials"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.user})"


class SecurityRecoveryRequest(models.Model):
    """
    Solicitação blindada de recuperação de perda de 2FA/Passkey com código OTP
    por e-mail (armazenado apenas via hash) e quarentena de segurança (cooldown).
    Tabela: security_recovery_requests
    """

    class Status(models.TextChoices):
        AWAITING_EMAIL = "awaiting_email", "Aguardando Verificação de E-mail"
        PENDING_COOLDOWN = "pending_cooldown", "Em Quarentena de Segurança"
        COMPLETED = "completed", "Concluída"
        CANCELLED = "cancelled", "Cancelada"
        EXPIRED = "expired", "Expirada"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="security_recovery_requests",
        verbose_name="Usuário",
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.AWAITING_EMAIL,
        db_index=True,
        verbose_name="Status",
    )
    email_otp_hash = models.CharField(
        max_length=128,
        verbose_name="Hash do Código OTP",
    )
    email_otp_attempts = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Tentativas de OTP",
    )
    email_otp_expires_at = models.DateTimeField(
        verbose_name="Expiração do OTP",
    )
    action_token = models.UUIDField(
        default=uuid4,
        unique=True,
        db_index=True,
        verbose_name="Token de Ação",
    )
    unlocks_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Liberação Pós-Quarentena",
    )
    requested_ip = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name="IP Solicitante",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Criada em",
    )
    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Resolvida em",
    )

    class Meta:
        verbose_name = "Solicitação de Recuperação de Segurança"
        verbose_name_plural = "Solicitações de Recuperação de Segurança"
        db_table = "security_recovery_requests"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} [{self.get_status_display()}]"

    @property
    def is_otp_expired(self) -> bool:
        return timezone.now() > self.email_otp_expires_at

    @property
    def is_unlocked(self) -> bool:
        return bool(self.unlocks_at and timezone.now() >= self.unlocks_at)


class SecurityAuditLog(models.Model):
    """
    Registro imutável de eventos críticos de segurança da conta do usuário.
    Tabela: security_audit_logs
    """

    class EventType(models.TextChoices):
        PASSKEY_REGISTERED = "passkey_registered", "Chave de Acesso Cadastrada"
        PASSKEY_LOGIN = "passkey_login", "Login via Chave de Acesso"
        PASSKEY_REMOVED = "passkey_removed", "Chave de Acesso Removida"
        PASSKEY_CLONE_SUSPECTED = "passkey_clone_suspected", "Suspeita de Clonagem de Passkey"
        PASSWORD_RESET_REQUESTED = "password_reset_requested", "Redefinição de Senha Solicitada"
        PASSWORD_RESET_COMPLETED = "password_reset_completed", "Senha Redefinida"
        RECOVERY_REQUESTED = "recovery_requested", "Recuperação de 2FA/Chave Solicitada"
        RECOVERY_COOLDOWN_STARTED = "recovery_cooldown_started", "Quarentena de Recuperação Iniciada"
        RECOVERY_CANCELLED = "recovery_cancelled", "Recuperação Cancelada"
        RECOVERY_COMPLETED = "recovery_completed", "Recuperação Concluída"
        CLI_2FA_RESET = "2fa_cli_reset", "Reset de 2FA/Passkeys via CLI"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="security_audit_logs",
        verbose_name="Usuário",
    )
    event_type = models.CharField(
        max_length=50,
        choices=EventType.choices,
        db_index=True,
        verbose_name="Tipo de Evento",
    )
    description = models.CharField(
        max_length=255,
        verbose_name="Descrição",
    )
    ip_address = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name="Endereço IP",
    )
    user_agent = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="User-Agent",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Registrado em",
    )

    class Meta:
        verbose_name = "Log de Auditoria de Segurança"
        verbose_name_plural = "Logs de Auditoria de Segurança"
        db_table = "security_audit_logs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.event_type}] {self.user} — {self.created_at:%d/%m/%Y %H:%M}"
