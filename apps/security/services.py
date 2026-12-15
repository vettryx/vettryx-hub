"""
==============================================================================
Módulo: Serviços de Segurança Avançada (Security Services)
Caminho: apps/security/services.py
==============================================================================

Helpers de auditoria, resolução dinâmica de RP ID/Origin WebAuthn, revogação
de sessões ativas, limpeza de dispositivos MFA/Passkeys e roteamento pós-login.
"""

from __future__ import annotations

import ipaddress
import logging
import secrets
import string
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.sessions.models import Session
from django.core.mail import send_mail
from django.db import OperationalError, ProgrammingError
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice
from portal.models import ClientUser

from security.models import (
    SecurityAuditLog,
    UserSecurityState,
    WebAuthnCredential,
    record_and_validate_password_history,
)

MAX_USER_AGENT_LEN = 255
SESSION_KEY_MASK_MIN_LEN = 12
INVITE_TTL_HOURS = 24
PCI_TEMP_PASSWORD_LENGTH = 16
logger = logging.getLogger(__name__)


def extract_client_ip(request) -> str | None:
    """Extrai IP do cliente com suporte a X-Forwarded-For e validação de formato."""
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    candidate = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def extract_user_agent(request) -> str:
    if request is None:
        return ""
    return (request.META.get("HTTP_USER_AGENT") or "")[:MAX_USER_AGENT_LEN]


def log_security_event(
    user,
    event_type: str,
    description: str,
    *,
    request=None,
) -> SecurityAuditLog:
    """Grava registro imutável de auditoria na trilha de segurança do usuário."""
    return SecurityAuditLog.objects.create(
        user=user,
        event_type=event_type,
        description=description[:255],
        ip_address=extract_client_ip(request),
        user_agent=extract_user_agent(request),
    )


def resolve_webauthn_rp_id(request) -> str:
    """Retorna WEBAUTHN_RP_ID configurado ou extrai hostname sem porta da requisição."""
    configured = (getattr(settings, "WEBAUTHN_RP_ID", "") or "").strip()
    if configured:
        return configured
    host = request.get_host().split(":")[0].strip().lower()
    return host or "localhost"


def resolve_webauthn_rp_name() -> str:
    return (getattr(settings, "WEBAUTHN_RP_NAME", "") or "VETTRYX Hub").strip()


def resolve_webauthn_origin(request) -> str:
    """Retorna WEBAUTHN_ORIGIN configurado ou `scheme://host` da requisição."""
    configured = (getattr(settings, "WEBAUTHN_ORIGIN", "") or "").strip()
    if configured:
        return configured.rstrip("/")
    return f"{request.scheme}://{request.get_host()}"


def user_has_mfa_or_passkeys(user) -> bool:
    """Retorna True se o usuário possuir TOTP confirmado ou Passkey ativa."""
    has_totp = TOTPDevice.objects.filter(user=user, confirmed=True).exists()
    if has_totp:
        return True
    return WebAuthnCredential.objects.filter(user=user, is_active=True).exists()


def clear_user_mfa_and_passkeys(user) -> dict[str, int]:
    """Remove todos os dispositivos TOTP, StaticDevice e WebAuthnCredential da conta."""
    totp_deleted, _ = TOTPDevice.objects.filter(user=user).delete()
    static_deleted, _ = StaticDevice.objects.filter(user=user).delete()
    passkeys_deleted, _ = WebAuthnCredential.objects.filter(user=user).delete()
    return {
        "totp": totp_deleted,
        "static": static_deleted,
        "passkeys": passkeys_deleted,
    }


def invalidate_other_user_sessions(user, *, exclude_session_key: str | None = None) -> int:
    """Encerra sessões ativas do usuário no banco (preservando opcionalmente a sessão atual)."""
    deleted_count = 0
    try:
        active_sessions = Session.objects.filter(expire_date__gte=timezone.now())
        for session in active_sessions:
            if exclude_session_key and session.session_key == exclude_session_key:
                continue
            try:
                data = session.get_decoded()
            except Exception as exc:
                logger.debug("Sessão ignorada ao decodificar para invalidação: %s", exc)
                continue
            if str(data.get("_auth_user_id")) == str(user.pk):
                session.delete()
                deleted_count += 1
    except (OperationalError, ProgrammingError):
        return 0
    return deleted_count


def list_active_user_sessions(user, *, current_session_key: str | None = None) -> list[dict]:
    """Lista todas as sessões ativas do usuário no banco de sessões do Django."""
    sessions_list: list[dict] = []
    try:
        active_sessions = Session.objects.filter(expire_date__gte=timezone.now()).order_by(
            "-expire_date"
        )
        for session in active_sessions:
            try:
                data = session.get_decoded()
            except Exception as exc:
                logger.debug("Sessão ignorada ao decodificar para listagem: %s", exc)
                continue
            if str(data.get("_auth_user_id")) != str(user.pk):
                continue
            key = session.session_key or ""
            is_current = bool(current_session_key and key == current_session_key)
            masked_key = (
                f"{key[:6]}•••{key[-4:]}" if len(key) >= SESSION_KEY_MASK_MIN_LEN else "••••••••"
            )
            sessions_list.append(
                {
                    "session_key": key,
                    "masked_key": masked_key,
                    "expire_date": session.expire_date,
                    "is_current": is_current,
                }
            )
    except (OperationalError, ProgrammingError):
        return []

    sessions_list.sort(key=lambda item: (not item["is_current"], -item["expire_date"].timestamp()))
    return sessions_list


def get_user_initials(user) -> str:
    """Retorna 1 ou 2 iniciais maiúsculas para o avatar fallback do usuário."""
    first = (getattr(user, "first_name", "") or "").strip()
    last = (getattr(user, "last_name", "") or "").strip()
    if first and last:
        return f"{first[0]}{last[0]}".upper()
    if first:
        return first[:2].upper()
    username = (user.get_username() if hasattr(user, "get_username") else str(user)) or "U"
    return username[:2].upper()


def resolve_post_login_url(user) -> str:
    """Determina URL de destino pós-login respeitando Staff (/) vs Portal (/portal/)."""
    if user.is_staff:
        return reverse("common:dashboard")
    has_portal = ClientUser.objects.filter(
        user=user,
        idle=False,
        client__idle=False,
    ).exists()
    if has_portal:
        return reverse("portal:dashboard")
    return reverse("common:post_login_redirect")


def generate_pci_temp_password(length: int = PCI_TEMP_PASSWORD_LENGTH) -> str:
    """
    Gera senha temporária aleatória (padrão 16 caracteres) atendendo 100% à
    Política de Senhas Fortes (maiúsculas, minúsculas, dígitos e símbolos especiais).
    """
    target_len = max(12, length)
    safe_specials = "!@#$%^&*-_=+?"
    pools = (
        string.ascii_uppercase,
        string.ascii_lowercase,
        string.digits,
        safe_specials,
    )
    chars = [secrets.choice(pool) for pool in pools for _ in range(2)]
    all_chars = "".join(pools)
    chars.extend(secrets.choice(all_chars) for _ in range(target_len - len(chars)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def issue_account_invite(user, *, request=None, actor=None) -> tuple[str, UserSecurityState]:
    """
    Onboarding Zero-Knowledge: desabilita senha local, grava hash do token de
    convite (validade 24h), envia e-mail com link de ativação e grava auditoria.
    """
    user.set_unusable_password()
    user.save(update_fields=["password"])

    raw_token = secrets.token_urlsafe(32)
    expires_at = timezone.now() + timedelta(hours=INVITE_TTL_HOURS)
    state, _ = UserSecurityState.objects.update_or_create(
        user=user,
        defaults={
            "must_change_password": False,
            "invite_token_hash": make_password(raw_token),
            "invite_expires_at": expires_at,
        },
    )

    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    rel_url = reverse("security:account_activate", kwargs={"uidb64": uidb64, "token": raw_token})
    activation_url = request.build_absolute_uri(rel_url) if request is not None else rel_url

    if user.email:
        send_mail(
            subject="[VETTRYX Hub] Ative sua conta e defina sua senha de acesso",
            message=(
                f"Olá {user.first_name or user.get_username()},\n\n"
                f"Uma conta foi criada para você no VETTRYX Hub (usuário: {user.get_username()}).\n"
                f"Acesse o link exclusivo abaixo (válido por {INVITE_TTL_HOURS} horas) para definir "
                f"sua senha pessoal e ativar seu acesso:\n\n"
                f"  {activation_url}\n\n"
                f"Por segurança, nunca compartilhe este link.\n"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )

    actor_label = f" por {actor.get_username()}" if actor is not None else ""
    log_security_event(
        user,
        SecurityAuditLog.EventType.ACCOUNT_INVITE_SENT,
        f"Link de ativação Zero-Knowledge (24h) emitido{actor_label}.",
        request=request,
    )
    return activation_url, state


def issue_temporary_password(user, *, request=None, actor=None) -> tuple[str, UserSecurityState]:
    """
    Contingência Zero-Knowledge: gera senha aleatória de 16 caracteres, ativa
    `must_change_password=True`, grava histórico e registra auditoria.
    """
    temp_password = generate_pci_temp_password(PCI_TEMP_PASSWORD_LENGTH)
    user.set_password(temp_password)
    user.save(update_fields=["password"])

    record_and_validate_password_history(user, temp_password, check_reuse=False)
    state, _ = UserSecurityState.objects.update_or_create(
        user=user,
        defaults={
            "must_change_password": True,
            "password_changed_at": timezone.now(),
            "invite_token_hash": "",
            "invite_expires_at": None,
        },
    )

    actor_label = f" por {actor.get_username()}" if actor is not None else ""
    log_security_event(
        user,
        SecurityAuditLog.EventType.TEMP_PASSWORD_ISSUED,
        f"Senha temporária forte (16 chars) emitida{actor_label} com troca obrigatória.",
        request=request,
    )
    return temp_password, state
