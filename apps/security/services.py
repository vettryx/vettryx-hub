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

from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import OperationalError, ProgrammingError
from django.urls import reverse
from django.utils import timezone
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice
from portal.models import ClientUser

from security.models import SecurityAuditLog, WebAuthnCredential

MAX_USER_AGENT_LEN = 255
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
