"""
==============================================================================
Módulo: Views de Passkeys/WebAuthn, Reset de Senha e Recuperação Blindada
Caminho: apps/security/views.py
==============================================================================
"""

from __future__ import annotations

import json
import secrets
import time
from datetime import timedelta

import webauthn
from common.views import StaffRequiredMixin
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth import login as auth_login
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    PasswordChangeDoneView,
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views import View
from django.views.generic import FormView, ListView
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice
from portal.models import ClientUser
from two_factor.utils import default_device
from two_factor.views import ProfileView as TwoFactorProfileView
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from security.forms import (
    AccountActivateForm,
    HubPasswordChangeForm,
    RecoveryRequestForm,
    RecoveryVerifyOTPForm,
    StaffUserCreateForm,
    StaffUserUpdateForm,
    UserProfileForm,
)
from security.models import (
    SecurityAuditLog,
    SecurityRecoveryRequest,
    UserSecurityState,
    WebAuthnCredential,
    record_and_validate_password_history,
)
from security.services import (
    clear_user_mfa_and_passkeys,
    extract_client_ip,
    get_user_initials,
    invalidate_other_user_sessions,
    issue_account_invite,
    issue_temporary_password,
    list_active_user_sessions,
    log_security_event,
    resolve_post_login_url,
    resolve_webauthn_origin,
    resolve_webauthn_rp_id,
    resolve_webauthn_rp_name,
    user_has_mfa_or_passkeys,
)

User = get_user_model()

WEBAUTHN_CHALLENGE_TTL_SECONDS = 60
SESSION_REG_CHALLENGE = "webauthn_reg_challenge"
SESSION_REG_EXPIRES = "webauthn_reg_expires_at"
SESSION_AUTH_CHALLENGE = "webauthn_auth_challenge"
SESSION_AUTH_EXPIRES = "webauthn_auth_expires_at"

RECOVERY_RATE_LIMIT_MAX = 5
RECOVERY_RATE_LIMIT_WINDOW_SECONDS = 900  # 15 minutos
RECOVERY_OTP_TTL_MINUTES = 10
RECOVERY_OTP_MAX_ATTEMPTS = 3
RECENT_AUDIT_LOGS_LIMIT = 10


def _parse_json_body(request) -> dict | None:
    try:
        raw = request.body.decode("utf-8") if request.body else "{}"
        parsed = json.loads(raw or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _normalize_b64url(value: str) -> str:
    """Normaliza base64url removendo padding `=` para comparação consistente."""
    return (value or "").strip().rstrip("=")


# ==============================================================================
# 1. PERFIL DE SEGURANÇA (2FA + PASSKEYS + AUDITORIA RECENTE)
# ==============================================================================


class HubSecurityProfileView(TwoFactorProfileView):
    """Estende o perfil 2FA com Passkeys cadastradas e trilha de auditoria recente."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context["passkeys"] = user.webauthn_credentials.filter(is_active=True).order_by(
            "-created_at"
        )
        context["security_audit_logs"] = user.security_audit_logs.all()[:RECENT_AUDIT_LOGS_LIMIT]
        context["active_recovery_request"] = user.security_recovery_requests.filter(
            status__in=[
                SecurityRecoveryRequest.Status.AWAITING_EMAIL,
                SecurityRecoveryRequest.Status.PENDING_COOLDOWN,
            ]
        ).first()
        return context


# ==============================================================================
# 2. PASSKEYS / WEBAUTHN (CADASTRO, LOGIN E REMOÇÃO)
# ==============================================================================


class PasskeyRegisterOptionsView(LoginRequiredMixin, View):
    """POST /account/passkeys/register/options/ — gera desafio WebAuthn de registro."""

    def post(self, request, *args, **kwargs):
        user = request.user
        existing = user.webauthn_credentials.filter(is_active=True).values_list(
            "credential_id", flat=True
        )
        exclude_credentials = [
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(cred_id))
            for cred_id in existing
        ]

        options = webauthn.generate_registration_options(
            rp_id=resolve_webauthn_rp_id(request),
            rp_name=resolve_webauthn_rp_name(),
            user_id=str(user.pk).encode("utf-8"),
            user_name=user.get_username(),
            user_display_name=user.get_full_name() or user.get_username(),
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.PREFERRED,
            ),
            exclude_credentials=exclude_credentials,
            timeout=WEBAUTHN_CHALLENGE_TTL_SECONDS * 1000,
        )

        request.session[SESSION_REG_CHALLENGE] = bytes_to_base64url(options.challenge)
        request.session[SESSION_REG_EXPIRES] = time.time() + WEBAUTHN_CHALLENGE_TTL_SECONDS

        return JsonResponse(json.loads(webauthn.options_to_json(options)))


class PasskeyRegisterVerifyView(LoginRequiredMixin, View):
    """POST /account/passkeys/register/verify/ — valida resposta WebAuthn e salva Passkey."""

    def post(self, request, *args, **kwargs):
        body = _parse_json_body(request)
        if body is None:
            return JsonResponse({"detail": "Payload JSON inválido."}, status=400)

        challenge_b64 = request.session.pop(SESSION_REG_CHALLENGE, None)
        expires_at = request.session.pop(SESSION_REG_EXPIRES, 0)

        if not challenge_b64 or time.time() > float(expires_at or 0):
            return JsonResponse(
                {"detail": "Desafio WebAuthn ausente ou expirado. Tente novamente."},
                status=400,
            )

        credential_payload = body.get("credential")
        if not credential_payload:
            return JsonResponse({"detail": "Campo 'credential' é obrigatório."}, status=400)

        key_name = (str(body.get("name") or "").strip() or "Chave de Acesso")[:100]

        try:
            verification = webauthn.verify_registration_response(
                credential=credential_payload,
                expected_challenge=base64url_to_bytes(challenge_b64),
                expected_rp_id=resolve_webauthn_rp_id(request),
                expected_origin=resolve_webauthn_origin(request),
            )
        except (InvalidRegistrationResponse, ValueError, KeyError) as exc:
            return JsonResponse(
                {"detail": f"Falha ao verificar registro da chave de acesso: {exc}"},
                status=400,
            )

        cred_id_b64 = _normalize_b64url(bytes_to_base64url(verification.credential_id))
        if WebAuthnCredential.objects.filter(credential_id=cred_id_b64).exists():
            return JsonResponse(
                {"detail": "Esta chave de acesso já está cadastrada."},
                status=409,
            )

        raw_transports = []
        if isinstance(credential_payload, dict):
            resp_obj = credential_payload.get("response") or {}
            if isinstance(resp_obj, dict) and isinstance(resp_obj.get("transports"), list):
                raw_transports = [str(t)[:32] for t in resp_obj["transports"]]

        cred = WebAuthnCredential.objects.create(
            user=request.user,
            name=key_name,
            credential_id=cred_id_b64,
            public_key=bytes_to_base64url(verification.credential_public_key),
            sign_count=int(getattr(verification, "sign_count", 0) or 0),
            transports=raw_transports,
            aaguid=str(getattr(verification, "aaguid", "") or "")[:64],
            is_active=True,
        )

        log_security_event(
            request.user,
            SecurityAuditLog.EventType.PASSKEY_REGISTERED,
            f"Chave de acesso '{cred.name}' cadastrada com sucesso.",
            request=request,
        )

        return JsonResponse(
            {
                "status": "ok",
                "credential": {
                    "id": cred.pk,
                    "name": cred.name,
                },
            },
            status=201,
        )


class PasskeyDeleteView(LoginRequiredMixin, View):
    """POST /account/passkeys/<int:pk>/delete/ — remove uma Passkey do próprio usuário."""

    def post(self, request, pk, *args, **kwargs):
        cred = get_object_or_404(WebAuthnCredential, pk=pk, user=request.user, is_active=True)
        cred_name = cred.name
        cred.delete()

        remaining_protected = user_has_mfa_or_passkeys(request.user)
        suffix = "" if remaining_protected else " (atenção: nenhum método 2FA/Passkey restante)"
        log_security_event(
            request.user,
            SecurityAuditLog.EventType.PASSKEY_REMOVED,
            f"Chave de acesso '{cred_name}' removida{suffix}.",
            request=request,
        )

        if not remaining_protected:
            messages.warning(
                request,
                f"Chave '{cred_name}' removida. Atenção: sua conta ficou sem 2FA nem Passkey ativo.",
            )
        else:
            messages.success(request, f"Chave de acesso '{cred_name}' removida com sucesso.")

        return redirect("two_factor:profile")


class PasskeyLoginOptionsView(View):
    """POST /account/passkeys/login/options/ — gera desafio de login (com ou sem username)."""

    def post(self, request, *args, **kwargs):
        body = _parse_json_body(request)
        if body is None:
            return JsonResponse({"detail": "Payload JSON inválido."}, status=400)

        username = str(body.get("username") or "").strip()
        allow_credentials = None

        if username:
            user = (
                User.objects.filter(Q(username__iexact=username) | Q(email__iexact=username))
                .filter(is_active=True)
                .first()
            )
            if user is not None:
                cred_ids = list(
                    user.webauthn_credentials.filter(is_active=True).values_list(
                        "credential_id", flat=True
                    )
                )
                if cred_ids:
                    allow_credentials = [
                        PublicKeyCredentialDescriptor(id=base64url_to_bytes(cid))
                        for cid in cred_ids
                    ]

        options = webauthn.generate_authentication_options(
            rp_id=resolve_webauthn_rp_id(request),
            allow_credentials=allow_credentials,
            user_verification=UserVerificationRequirement.PREFERRED,
            timeout=WEBAUTHN_CHALLENGE_TTL_SECONDS * 1000,
        )

        request.session[SESSION_AUTH_CHALLENGE] = bytes_to_base64url(options.challenge)
        request.session[SESSION_AUTH_EXPIRES] = time.time() + WEBAUTHN_CHALLENGE_TTL_SECONDS

        return JsonResponse(json.loads(webauthn.options_to_json(options)))


class PasskeyLoginVerifyView(View):
    """POST /account/passkeys/login/verify/ — verifica Passkey, sign_count e autentica sessão."""

    @staticmethod
    def _extract_credential_id(credential_payload) -> str:
        if isinstance(credential_payload, dict):
            return _normalize_b64url(
                str(credential_payload.get("rawId") or credential_payload.get("id") or "")
            )
        if isinstance(credential_payload, str):
            try:
                parsed = json.loads(credential_payload)
                if isinstance(parsed, dict):
                    return _normalize_b64url(
                        str(parsed.get("rawId") or parsed.get("id") or "")
                    )
            except json.JSONDecodeError:
                return ""
        return ""

    def _resolve_login_context(self, request):
        body = _parse_json_body(request)
        if body is None:
            return None, JsonResponse({"detail": "Payload JSON inválido."}, status=400)

        challenge_b64 = request.session.pop(SESSION_AUTH_CHALLENGE, None)
        expires_at = request.session.pop(SESSION_AUTH_EXPIRES, 0)
        if not challenge_b64 or time.time() > float(expires_at or 0):
            return None, JsonResponse(
                {"detail": "Desafio de autenticação ausente ou expirado. Tente novamente."},
                status=400,
            )

        credential_payload = body.get("credential") or body
        cred_id_b64 = self._extract_credential_id(credential_payload)
        if not cred_id_b64:
            return None, JsonResponse({"detail": "Identificador da credencial ausente."}, status=400)

        cred = (
            WebAuthnCredential.objects.select_related("user")
            .filter(credential_id=cred_id_b64, is_active=True)
            .first()
        )
        if cred is None or not cred.user.is_active:
            return None, JsonResponse(
                {"detail": "Chave de acesso não reconhecida ou inativa."}, status=401
            )

        return (challenge_b64, credential_payload, cred), None

    def post(self, request, *args, **kwargs):
        resolved, error_response = self._resolve_login_context(request)
        if error_response is not None:
            return error_response

        challenge_b64, credential_payload, cred = resolved

        try:
            verification = webauthn.verify_authentication_response(
                credential=credential_payload,
                expected_challenge=base64url_to_bytes(challenge_b64),
                expected_rp_id=resolve_webauthn_rp_id(request),
                expected_origin=resolve_webauthn_origin(request),
                credential_public_key=base64url_to_bytes(cred.public_key),
                credential_current_sign_count=cred.sign_count,
            )
        except (InvalidAuthenticationResponse, ValueError, KeyError) as exc:
            return JsonResponse(
                {"detail": f"Falha na verificação da chave de acesso: {exc}"},
                status=401,
            )

        new_sign_count = int(getattr(verification, "new_sign_count", 0) or 0)
        if cred.sign_count > 0 and new_sign_count <= cred.sign_count:
            log_security_event(
                cred.user,
                SecurityAuditLog.EventType.PASSKEY_CLONE_SUSPECTED,
                (
                    f"Regressão suspeita de sign_count na chave '{cred.name}' "
                    f"(atual={cred.sign_count}, recebido={new_sign_count})."
                ),
                request=request,
            )
            return JsonResponse(
                {
                    "detail": (
                        "Anomalia detectada no contador da chave de acesso (possível clonagem). "
                        "Login bloqueado por segurança."
                    )
                },
                status=401,
            )

        cred.sign_count = new_sign_count
        cred.last_used_at = timezone.now()
        cred.save(update_fields=["sign_count", "last_used_at"])

        auth_login(request, cred.user, backend="django.contrib.auth.backends.ModelBackend")
        otp_dev = default_device(cred.user)
        if otp_dev is not None:
            otp_login(request, otp_dev)

        log_security_event(
            cred.user,
            SecurityAuditLog.EventType.PASSKEY_LOGIN,
            f"Login realizado com a chave de acesso '{cred.name}'.",
            request=request,
        )

        return JsonResponse(
            {
                "status": "ok",
                "redirect_url": resolve_post_login_url(cred.user),
            }
        )


# ==============================================================================
# 3. ESQUECIMENTO DE SENHA BLINDADO (/account/password/reset/)
# ==============================================================================


class HubPasswordResetView(PasswordResetView):
    """Solicitação de redefinição de senha sem vazar existência de e-mails."""

    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    success_url = reverse_lazy("security:password_reset_done")

    def form_valid(self, form):
        email = (form.cleaned_data.get("email") or "").strip()
        if email:
            for user in User.objects.filter(email__iexact=email, is_active=True):
                log_security_event(
                    user,
                    SecurityAuditLog.EventType.PASSWORD_RESET_REQUESTED,
                    "Solicitação de link de redefinição de senha enviada por e-mail.",
                    request=self.request,
                )
        return super().form_valid(form)


class HubPasswordResetDoneView(PasswordResetDoneView):
    template_name = "registration/password_reset_done.html"


class HubPasswordResetConfirmView(PasswordResetConfirmView):
    """
    Confirmação de nova senha: preserva 100% dos dispositivos 2FA/Passkeys,
    encerra outras sessões ativas e registra evento na trilha de auditoria.
    """

    template_name = "registration/password_reset_confirm.html"
    success_url = reverse_lazy("security:password_reset_complete")

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.user is not None:
            invalidate_other_user_sessions(
                self.user,
                exclude_session_key=self.request.session.session_key,
            )
            log_security_event(
                self.user,
                SecurityAuditLog.EventType.PASSWORD_RESET_COMPLETED,
                "Senha redefinida com sucesso (2FA e Passkeys preservados; sessões anteriores encerradas).",
                request=self.request,
            )
        return response


class HubPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "registration/password_reset_complete.html"


# ==============================================================================
# 4. RECUPERAÇÃO BLINDADA DE 2FA / PASSKEYS COM QUARENTENA (/account/recovery/)
# ==============================================================================


class RecoveryRequestView(FormView):
    """
    Passo 1 (/account/recovery/): valida usuário/e-mail + senha atual com rate
    limit por IP, gera OTP de 6 dígitos (hash) e envia por e-mail.
    """

    template_name = "security/recovery_request.html"
    form_class = RecoveryRequestForm

    def _check_and_increment_rate_limit(self, ip_address: str) -> bool:
        cache_key = f"vettryx:recovery_rl:{ip_address}"
        attempts = int(cache.get(cache_key, 0) or 0)
        if attempts >= RECOVERY_RATE_LIMIT_MAX:
            return False
        cache.set(cache_key, attempts + 1, RECOVERY_RATE_LIMIT_WINDOW_SECONDS)
        return True

    def form_valid(self, form):
        client_ip = extract_client_ip(self.request) or "unknown"
        if not self._check_and_increment_rate_limit(client_ip):
            form.add_error(
                None,
                "Limite de tentativas excedido. Aguarde 15 minutos antes de tentar novamente.",
            )
            return self.form_invalid(form)

        identifier = form.cleaned_data["username_or_email"].strip()
        password = form.cleaned_data["current_password"]

        user = (
            User.objects.filter(Q(username__iexact=identifier) | Q(email__iexact=identifier))
            .filter(is_active=True)
            .first()
        )
        if user is None or not user.check_password(password):
            form.add_error(None, "Credenciais inválidas. Verifique usuário/e-mail e senha atual.")
            return self.form_invalid(form)

        if not user_has_mfa_or_passkeys(user):
            form.add_error(
                None,
                "Esta conta não possui 2FA nem Chave de Acesso configurados. Faça login normalmente.",
            )
            return self.form_invalid(form)

        if not user.email:
            form.add_error(
                None,
                "Esta conta não possui e-mail cadastrado. Solicite apoio via comando CLI reset_user_2fa.",
            )
            return self.form_invalid(form)

        # Expira solicitações antigas pendentes de OTP para evitar acúmulo
        now = timezone.now()
        SecurityRecoveryRequest.objects.filter(
            user=user,
            status=SecurityRecoveryRequest.Status.AWAITING_EMAIL,
        ).update(status=SecurityRecoveryRequest.Status.EXPIRED, resolved_at=now)

        otp_code = f"{secrets.randbelow(1_000_000):06d}"
        recovery_req = SecurityRecoveryRequest.objects.create(
            user=user,
            status=SecurityRecoveryRequest.Status.AWAITING_EMAIL,
            email_otp_hash=make_password(otp_code),
            email_otp_expires_at=now + timedelta(minutes=RECOVERY_OTP_TTL_MINUTES),
            requested_ip=extract_client_ip(self.request),
        )

        send_mail(
            subject="[VETTRYX Hub] Código de verificação para recuperação de segurança",
            message=(
                f"Olá {user.get_username()},\n\n"
                f"Recebemos uma solicitação para recuperar o acesso 2FA/Passkey da sua conta.\n"
                f"Seu código de verificação (válido por {RECOVERY_OTP_TTL_MINUTES} minutos) é:\n\n"
                f"    {otp_code}\n\n"
                f"Se você NÃO fez esta solicitação, ignore este e-mail e altere sua senha imediatamente.\n"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )

        log_security_event(
            user,
            SecurityAuditLog.EventType.RECOVERY_REQUESTED,
            "Solicitação de recuperação de 2FA/Passkey iniciada (OTP enviado por e-mail).",
            request=self.request,
        )

        return redirect("security:recovery_verify", token=recovery_req.action_token)


class RecoveryVerifyOTPView(FormView):
    """
    Passo 2 (/account/recovery/verify/<uuid:token>/): valida OTP de 6 dígitos
    (máx 3 tentativas), ativa quarentena de 48h e envia e-mail urgente de alerta.
    """

    template_name = "security/recovery_verify.html"
    form_class = RecoveryVerifyOTPForm

    def dispatch(self, request, *args, **kwargs):
        self.recovery_req = get_object_or_404(
            SecurityRecoveryRequest.objects.select_related("user"),
            action_token=kwargs["token"],
        )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["recovery_req"] = self.recovery_req
        context["remaining_attempts"] = max(
            0,
            RECOVERY_OTP_MAX_ATTEMPTS - self.recovery_req.email_otp_attempts,
        )
        context["cooldown_hours"] = getattr(settings, "SECURITY_RECOVERY_COOLDOWN_HOURS", 48)
        return context

    def form_valid(self, form):
        req = self.recovery_req
        now = timezone.now()

        if req.status != SecurityRecoveryRequest.Status.AWAITING_EMAIL:
            form.add_error(None, "Esta solicitação de recuperação não está mais aguardando código.")
            return self.form_invalid(form)

        if req.is_otp_expired:
            req.status = SecurityRecoveryRequest.Status.EXPIRED
            req.resolved_at = now
            req.save(update_fields=["status", "resolved_at"])
            form.add_error(None, "Código expirado. Inicie uma nova solicitação de recuperação.")
            return self.form_invalid(form)

        otp_code = form.cleaned_data["otp_code"]
        if not check_password(otp_code, req.email_otp_hash):
            req.email_otp_attempts += 1
            update_fields = ["email_otp_attempts"]
            if req.email_otp_attempts >= RECOVERY_OTP_MAX_ATTEMPTS:
                req.status = SecurityRecoveryRequest.Status.EXPIRED
                req.resolved_at = now
                update_fields.extend(["status", "resolved_at"])
                req.save(update_fields=update_fields)
                form.add_error(
                    None,
                    "Número máximo de 3 tentativas atingido. Solicitação invalidada por segurança.",
                )
            else:
                req.save(update_fields=update_fields)
                left = RECOVERY_OTP_MAX_ATTEMPTS - req.email_otp_attempts
                form.add_error(
                    "otp_code",
                    f"Código incorreto. Restam {left} tentativa(s).",
                )
            return self.form_invalid(form)

        # OTP válido -> entra em quarentena (cooldown)
        cooldown_hours = int(getattr(settings, "SECURITY_RECOVERY_COOLDOWN_HOURS", 48))
        req.status = SecurityRecoveryRequest.Status.PENDING_COOLDOWN
        req.unlocks_at = now + timedelta(hours=cooldown_hours)
        req.save(update_fields=["status", "unlocks_at"])

        cancel_url = self.request.build_absolute_uri(
            reverse("security:recovery_cancel", args=[req.action_token])
        )
        complete_url = self.request.build_absolute_uri(
            reverse("security:recovery_complete", args=[req.action_token])
        )

        send_mail(
            subject="[URGENTE — VETTRYX Hub] Quarentena de recuperação de 2FA/Chaves iniciada",
            message=(
                f"ALERTA DE SEGURANÇA — {req.user.get_username()}\n\n"
                f"Uma recuperação de perda de autenticador/Passkey foi confirmada para sua conta.\n"
                f"Por proteção, a conta entrou em quarentena por {cooldown_hours} horas "
                f"(liberação prevista: {req.unlocks_at:%d/%m/%Y %H:%M UTC}).\n\n"
                f"SE NÃO FOI VOCÊ, CANCELE IMEDIATAMENTE EM 1 CLIQUE:\n"
                f"  {cancel_url}\n\n"
                f"Se foi você, após o término da quarentena acesse o link abaixo para concluir:\n"
                f"  {complete_url}\n"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[req.user.email],
            fail_silently=False,
        )

        log_security_event(
            req.user,
            SecurityAuditLog.EventType.RECOVERY_COOLDOWN_STARTED,
            f"Quarentena de segurança iniciada ({cooldown_hours}h) até {req.unlocks_at:%d/%m/%Y %H:%M}.",
            request=self.request,
        )

        return render(
            self.request,
            "security/recovery_cooldown.html",
            {
                "recovery_req": req,
                "cooldown_hours": cooldown_hours,
                "cancel_url": reverse("security:recovery_cancel", args=[req.action_token]),
                "complete_url": reverse("security:recovery_complete", args=[req.action_token]),
            },
        )


class RecoveryCancelView(View):
    """Cancelamento imediato em 1 clique (/account/recovery/cancel/<uuid:token>/)."""

    def _handle_cancel(self, request, token):
        req = get_object_or_404(
            SecurityRecoveryRequest.objects.select_related("user"),
            action_token=token,
        )
        cancelled_now = False
        if req.status in (
            SecurityRecoveryRequest.Status.AWAITING_EMAIL,
            SecurityRecoveryRequest.Status.PENDING_COOLDOWN,
        ):
            req.status = SecurityRecoveryRequest.Status.CANCELLED
            req.resolved_at = timezone.now()
            req.save(update_fields=["status", "resolved_at"])
            invalidate_other_user_sessions(req.user)
            log_security_event(
                req.user,
                SecurityAuditLog.EventType.RECOVERY_CANCELLED,
                "Solicitação de recuperação cancelada imediatamente e sessões revogadas.",
                request=request,
            )
            cancelled_now = True

        return render(
            request,
            "security/recovery_cancelled.html",
            {"recovery_req": req, "cancelled_now": cancelled_now},
        )

    def get(self, request, token, *args, **kwargs):
        return self._handle_cancel(request, token)

    def post(self, request, token, *args, **kwargs):
        return self._handle_cancel(request, token)


class RecoveryCompleteView(View):
    """Conclusão pós-quarentena (/account/recovery/complete/<uuid:token>/)."""

    def get(self, request, token, *args, **kwargs):
        req = get_object_or_404(
            SecurityRecoveryRequest.objects.select_related("user"),
            action_token=token,
        )
        return render(
            request,
            "security/recovery_complete.html",
            {
                "recovery_req": req,
                "can_complete": (
                    req.status == SecurityRecoveryRequest.Status.PENDING_COOLDOWN
                    and req.is_unlocked
                ),
            },
        )

    def post(self, request, token, *args, **kwargs):
        req = get_object_or_404(
            SecurityRecoveryRequest.objects.select_related("user"),
            action_token=token,
        )
        if req.status != SecurityRecoveryRequest.Status.PENDING_COOLDOWN:
            return HttpResponseForbidden(
                "Esta solicitação de recuperação não está disponível para conclusão."
            )

        if not req.is_unlocked:
            return HttpResponseForbidden(
                "A quarentena de segurança ainda está ativa. Aguarde o prazo de liberação."
            )

        counts = clear_user_mfa_and_passkeys(req.user)
        req.status = SecurityRecoveryRequest.Status.COMPLETED
        req.resolved_at = timezone.now()
        req.save(update_fields=["status", "resolved_at"])

        log_security_event(
            req.user,
            SecurityAuditLog.EventType.RECOVERY_COMPLETED,
            (
                f"Recuperação concluída após quarentena: {counts['totp']} TOTP, "
                f"{counts['static']} Backup e {counts['passkeys']} Passkey(s) removidos."
            ),
            request=request,
        )

        auth_login(request, req.user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(
            request,
            "Recuperação concluída! Configure imediatamente um novo 2FA ou Chave de Acesso (Passkey).",
        )
        return redirect("two_factor:profile")


# ==============================================================================
# 5. TROCA DE SENHA AUTENTICADA (SENHAS FORTES + HISTÓRICO) E ATIVAÇÃO POR CONVITE
# ==============================================================================


class HubPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    """Troca de senha autenticada gravando histórico de senhas e limpando troca obrigatória."""

    form_class = HubPasswordChangeForm
    template_name = "registration/password_change_form.html"
    success_url = reverse_lazy("security:password_change_done")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        base_template = "base.html"
        if not user.is_staff:
            portal_profile = (
                ClientUser.objects.select_related("client")
                .filter(user=user, idle=False, client__idle=False)
                .first()
            )
            if portal_profile is not None:
                base_template = "portal/base_portal.html"
                context["portal_profile"] = portal_profile
                context["portal_client"] = portal_profile.client
        security_state = getattr(user, "security_state", None)
        context.update(
            {
                "title": "Alterar Senha",
                "base_template": base_template,
                "must_change_password": bool(
                    security_state and security_state.must_change_password
                ),
            }
        )
        return context

    def form_valid(self, form):
        new_password = form.cleaned_data["new_password1"]
        response = super().form_valid(form)
        user = self.request.user

        record_and_validate_password_history(user, new_password, check_reuse=False)
        UserSecurityState.objects.update_or_create(
            user=user,
            defaults={
                "must_change_password": False,
                "password_changed_at": timezone.now(),
            },
        )
        update_session_auth_hash(self.request, user)
        log_security_event(
            user,
            SecurityAuditLog.EventType.PASSWORD_CHANGED,
            "Senha alterada pelo usuário (Política de Senhas Fortes e histórico atualizado).",
            request=self.request,
        )
        messages.success(self.request, "Sua senha pessoal foi atualizada com sucesso!")
        return response


class HubPasswordChangeDoneView(LoginRequiredMixin, PasswordChangeDoneView):
    template_name = "registration/password_change_done.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        base_template = "base.html"
        if not user.is_staff:
            portal_profile = (
                ClientUser.objects.select_related("client")
                .filter(user=user, idle=False, client__idle=False)
                .first()
            )
            if portal_profile is not None:
                base_template = "portal/base_portal.html"
                context["portal_profile"] = portal_profile
                context["portal_client"] = portal_profile.client
        context["title"] = "Senha Atualizada"
        context["base_template"] = base_template
        return context


class AccountActivateView(View):
    """
    Tela pública `/account/activate/<uidb64>/<token>/`: permite ao convidado
    definir sua própria senha forte, ativa a conta e direciona para 2FA/Passkey.
    """

    template_name = "registration/account_activate.html"

    @staticmethod
    def _resolve_invited_user(uidb64: str, token: str):
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.select_related("security_state").filter(pk=uid, is_active=True).first()
        except (TypeError, ValueError, OverflowError):
            return None, None

        if user is None:
            return None, None

        state = getattr(user, "security_state", None)
        if state is None or not state.invite_token_hash or not state.invite_expires_at:
            return None, None

        if timezone.now() > state.invite_expires_at:
            return None, None

        if not check_password(token, state.invite_token_hash):
            return None, None

        return user, state

    def get(self, request, uidb64, token, *args, **kwargs):
        user, _ = self._resolve_invited_user(uidb64, token)
        form = AccountActivateForm(user) if user is not None else None
        return render(
            request,
            self.template_name,
            {"validlink": user is not None, "invited_user": user, "form": form},
        )

    def post(self, request, uidb64, token, *args, **kwargs):
        user, state = self._resolve_invited_user(uidb64, token)
        if user is None or state is None:
            return render(
                request,
                self.template_name,
                {"validlink": False, "invited_user": None, "form": None},
                status=400,
            )

        form = AccountActivateForm(user, request.POST)
        if not form.is_valid():
            return render(
                request,
                self.template_name,
                {"validlink": True, "invited_user": user, "form": form},
            )

        new_password = form.cleaned_data["new_password1"]
        user.set_password(new_password)
        user.save(update_fields=["password"])

        record_and_validate_password_history(user, new_password, check_reuse=False)
        state.must_change_password = False
        state.password_changed_at = timezone.now()
        state.invite_token_hash = ""
        state.invite_expires_at = None
        state.save(
            update_fields=[
                "must_change_password",
                "password_changed_at",
                "invite_token_hash",
                "invite_expires_at",
                "updated_at",
            ]
        )

        log_security_event(
            user,
            SecurityAuditLog.EventType.ACCOUNT_ACTIVATED,
            "Conta ativada via link único Zero-Knowledge com senha forte.",
            request=request,
        )

        auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(
            request,
            "Conta ativada com sucesso! Recomendamos configurar agora seu 2FA ou Chave de Acesso (Passkey).",
        )
        return redirect("two_factor:profile")


# ==============================================================================
# 6. MEU PERFIL (/account/profile/)
# ==============================================================================


class UserProfileView(LoginRequiredMixin, FormView):
    """Permite editar perfil completo, foto, dados profissionais e gerenciar sessões ativas."""

    form_class = UserProfileForm
    template_name = "security/profile.html"
    success_url = reverse_lazy("security:profile")

    def _get_security_state(self) -> UserSecurityState | None:
        if not hasattr(self, "_cached_security_state"):
            self._cached_security_state = UserSecurityState.objects.filter(
                user=self.request.user
            ).first()
        return self._cached_security_state

    def get_initial(self):
        user = self.request.user
        security_state = self._get_security_state()
        return {
            "first_name": user.first_name or "",
            "last_name": user.last_name or "",
            "username": user.username or "",
            "email": user.email or "",
            "job_title": security_state.job_title if security_state else "",
            "phone": security_state.phone if security_state else "",
        }

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        kwargs["security_state"] = self._get_security_state()
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        base_template = "base.html"
        if not user.is_staff:
            portal_profile = (
                ClientUser.objects.select_related("client")
                .filter(user=user, idle=False, client__idle=False)
                .first()
            )
            if portal_profile is not None:
                base_template = "portal/base_portal.html"
                context["portal_profile"] = portal_profile
                context["portal_client"] = portal_profile.client

        security_state = self._get_security_state()
        active_sessions = list_active_user_sessions(
            user, current_session_key=self.request.session.session_key
        )
        other_sessions_count = sum(1 for item in active_sessions if not item["is_current"])
        recent_audit_logs = list(
            SecurityAuditLog.objects.filter(user=user).order_by("-created_at")[:5]
        )

        context.update(
            {
                "title": "Meu Perfil",
                "active_menu": "profile",
                "base_template": base_template,
                "security_state": security_state,
                "user_initials": get_user_initials(user),
                "has_totp": default_device(user) is not None,
                "passkeys_count": user.webauthn_credentials.filter(is_active=True).count(),
                "password_changed_at": (
                    security_state.password_changed_at if security_state else None
                ),
                "active_sessions": active_sessions,
                "other_sessions_count": other_sessions_count,
                "recent_audit_logs": recent_audit_logs,
            }
        )
        return context

    def form_valid(self, form):
        user = self.request.user
        user.first_name = (form.cleaned_data["first_name"] or "").strip()
        user.last_name = (form.cleaned_data["last_name"] or "").strip()
        user.username = form.cleaned_data["username"].strip()
        user.email = form.cleaned_data["email"].strip().lower()
        user.save(update_fields=["first_name", "last_name", "username", "email"])

        state, _ = UserSecurityState.objects.get_or_create(user=user)
        state.job_title = (form.cleaned_data.get("job_title") or "").strip()
        state.phone = (form.cleaned_data.get("phone") or "").strip()
        update_fields = ["job_title", "phone", "updated_at"]

        uploaded_avatar = form.cleaned_data.get("avatar")
        if uploaded_avatar:
            if state.avatar:
                state.avatar.delete(save=False)
            state.avatar = uploaded_avatar
            update_fields.append("avatar")

        state.save(update_fields=update_fields)

        if form.cleaned_data.get("sensitive_changed"):
            log_security_event(
                user,
                SecurityAuditLog.EventType.PROFILE_UPDATED,
                f"Dados sensíveis do perfil atualizados (usuário='{user.username}', e-mail='{user.email}').",
                request=self.request,
            )
            messages.success(
                self.request,
                "Perfil atualizado com sucesso! A alteração de usuário/e-mail foi registrada na auditoria.",
            )
        else:
            messages.success(self.request, "Dados do perfil atualizados com sucesso!")

        return super().form_valid(form)


class ProfileAvatarDeleteView(LoginRequiredMixin, View):
    """Remove imediatamente a foto de perfil do usuário autenticado."""

    def post(self, request, *args, **kwargs):
        state = UserSecurityState.objects.filter(user=request.user).first()
        removed = False
        if state and state.avatar:
            state.avatar.delete(save=False)
            state.avatar = None
            state.save(update_fields=["avatar", "updated_at"])
            removed = True
            log_security_event(
                request.user,
                SecurityAuditLog.EventType.PROFILE_UPDATED,
                "Foto de perfil removida pelo usuário.",
                request=request,
            )

        wants_json = (
            request.headers.get("x-requested-with") == "XMLHttpRequest"
            or "application/json" in (request.headers.get("accept") or "")
        )
        if wants_json:
            return JsonResponse(
                {
                    "status": "ok",
                    "removed": removed,
                    "initials": get_user_initials(request.user),
                }
            )

        messages.success(request, "Foto de perfil removida com sucesso.")
        return redirect("security:profile")


class ProfileSessionsRevokeView(LoginRequiredMixin, View):
    """Encerra todas as outras sessões ativas do usuário preservando a sessão atual."""

    def post(self, request, *args, **kwargs):
        revoked_count = invalidate_other_user_sessions(
            request.user,
            exclude_session_key=request.session.session_key,
        )
        log_security_event(
            request.user,
            SecurityAuditLog.EventType.SESSIONS_REVOKED,
            f"{revoked_count} outra(s) sessão(ões) encerrada(s) remotamente pelo usuário.",
            request=request,
        )

        wants_json = (
            request.headers.get("x-requested-with") == "XMLHttpRequest"
            or "application/json" in (request.headers.get("accept") or "")
        )
        if wants_json:
            return JsonResponse({"status": "ok", "revoked": revoked_count})

        if revoked_count:
            messages.success(
                request,
                f"{revoked_count} outra(s) sessão(ões) ativa(s) encerrada(s) com sucesso.",
            )
        else:
            messages.info(request, "Não havia outras sessões ativas para encerrar.")
        return redirect("security:profile")


# ==============================================================================
# 7. GESTÃO DE USUÁRIOS DA PLATAFORMA (/users/ — STAFF)
# ==============================================================================


class UserListView(StaffRequiredMixin, ListView):
    """Listagem administrativa de usuários com filtros de tipo, status e proteção 2FA/Passkey."""

    model = User
    template_name = "users/list.html"
    paginate_by = 25

    def get_queryset(self):
        totp_subquery = TOTPDevice.objects.filter(user_id=OuterRef("pk"), confirmed=True)
        passkey_subquery = WebAuthnCredential.objects.filter(user_id=OuterRef("pk"), is_active=True)

        qs = (
            User.objects.select_related("security_state", "client_portal_profile__client")
            .annotate(
                has_totp=Exists(totp_subquery),
                has_passkey=Exists(passkey_subquery),
            )
            .order_by("username")
        )

        q = (self.request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(username__icontains=q)
                | Q(email__icontains=q)
                | Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
            )

        user_type = (self.request.GET.get("user_type") or "").strip().lower()
        if user_type == "staff":
            qs = qs.filter(is_staff=True)
        elif user_type == "portal":
            qs = qs.filter(client_portal_profile__isnull=False)

        status_filter = (self.request.GET.get("status") or "").strip().lower()
        if status_filter == "active":
            qs = qs.filter(is_active=True)
        elif status_filter == "inactive":
            qs = qs.filter(is_active=False)
        elif status_filter == "pending":
            qs = qs.filter(
                security_state__invite_token_hash__gt="",
                security_state__invite_expires_at__gte=timezone.now(),
            )

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "title": "Gestão de Usuários",
                "active_menu": "users",
                "selected_user_type": self.request.GET.get("user_type", ""),
                "selected_status": self.request.GET.get("status", ""),
                "onboarding_flash": self.request.session.pop("onboarding_credential_flash", None),
            }
        )
        return context


class StaffUserCreateView(StaffRequiredMixin, FormView):
    """Criação de membro interno via Convite Zero-Knowledge ou Senha Temporária Forte."""

    form_class = StaffUserCreateForm
    template_name = "users/form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["actor"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "title": "Novo Usuário da Equipe",
                "active_menu": "users",
                "return_url": reverse("users:list"),
                "is_create": True,
            }
        )
        return context

    def form_valid(self, form):
        mode = form.cleaned_data["activation_mode"]
        is_super = (
            bool(form.cleaned_data.get("is_superuser", False))
            if self.request.user.is_superuser
            else False
        )

        with transaction.atomic():
            new_user = User.objects.create_user(
                username=form.cleaned_data["username"],
                email=form.cleaned_data["email"].strip().lower(),
                first_name=(form.cleaned_data.get("first_name") or "").strip(),
                last_name=(form.cleaned_data.get("last_name") or "").strip(),
                is_staff=bool(form.cleaned_data.get("is_staff", True)) or is_super,
                is_superuser=is_super,
                is_active=True,
            )

            if mode == "temp_password":
                temp_pwd, _ = issue_temporary_password(
                    new_user, request=self.request, actor=self.request.user
                )
                self.request.session["onboarding_credential_flash"] = {
                    "mode": "temp_password",
                    "username": new_user.username,
                    "value": temp_pwd,
                }
                messages.success(
                    self.request,
                    f"Usuário '{new_user.username}' criado com senha temporária forte (troca obrigatória no 1º login).",
                )
            else:
                activation_url, _ = issue_account_invite(
                    new_user, request=self.request, actor=self.request.user
                )
                self.request.session["onboarding_credential_flash"] = {
                    "mode": "invite_link",
                    "username": new_user.username,
                    "value": activation_url,
                }
                messages.success(
                    self.request,
                    f"Usuário '{new_user.username}' criado! Convite de ativação (24h) enviado por e-mail.",
                )

        return redirect("users:list")


class StaffUserUpdateView(StaffRequiredMixin, FormView):
    """Edição de membro interno com trava anti-lockout."""

    form_class = StaffUserUpdateForm
    template_name = "users/form.html"

    def dispatch(self, request, *args, **kwargs):
        self.target_user = get_object_or_404(User, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["actor"] = self.request.user
        kwargs["target_user"] = self.target_user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "title": f"Editar Usuário — {self.target_user.username}",
                "active_menu": "users",
                "target_user": self.target_user,
                "return_url": reverse("users:list"),
                "is_create": False,
            }
        )
        return context

    def form_valid(self, form):
        target = self.target_user
        target.username = form.cleaned_data["username"].strip()
        target.email = form.cleaned_data["email"].strip().lower()
        target.first_name = (form.cleaned_data.get("first_name") or "").strip()
        target.last_name = (form.cleaned_data.get("last_name") or "").strip()
        target.is_staff = bool(form.cleaned_data.get("is_staff", False))
        if self.request.user.is_superuser:
            target.is_superuser = bool(form.cleaned_data.get("is_superuser", False))
            if target.is_superuser:
                target.is_staff = True
        target.save(
            update_fields=["username", "email", "first_name", "last_name", "is_staff", "is_superuser"]
        )
        messages.success(self.request, f"Usuário '{target.username}' atualizado com sucesso.")
        return redirect("users:list")


class UserToggleActiveView(StaffRequiredMixin, View):
    """Ativa/inativa usuário com trava anti-lockout e revogação de sessões."""

    def post(self, request, pk, *args, **kwargs):
        target = get_object_or_404(User, pk=pk)

        if target.pk == request.user.pk:
            messages.error(request, "Operação bloqueada: você não pode inativar a própria conta.")
            return redirect("users:list")

        if target.is_active and target.is_superuser:
            other_supers = User.objects.filter(is_superuser=True, is_active=True).exclude(
                pk=target.pk
            )
            if not other_supers.exists():
                messages.error(
                    request,
                    "Operação bloqueada: não é possível inativar o último superusuário ativo.",
                )
                return redirect("users:list")

        target.is_active = not target.is_active
        target.save(update_fields=["is_active"])

        if not target.is_active:
            invalidate_other_user_sessions(target)

        label = "reativada" if target.is_active else "inativada"
        log_security_event(
            target,
            SecurityAuditLog.EventType.USER_STATUS_CHANGED,
            f"Conta {label} por {request.user.get_username()}.",
            request=request,
        )
        messages.success(request, f"Conta '{target.username}' {label} com sucesso.")
        return redirect("users:list")


class UserForceResetView(StaffRequiredMixin, View):
    """Dispara novo link de ativação/redefinição obrigatória (must_change_password=True)."""

    def post(self, request, pk, *args, **kwargs):
        target = get_object_or_404(User, pk=pk)
        activation_url, state = issue_account_invite(
            target, request=request, actor=request.user
        )
        state.must_change_password = True
        state.save(update_fields=["must_change_password", "updated_at"])
        invalidate_other_user_sessions(
            target,
            exclude_session_key=request.session.session_key if target.pk == request.user.pk else None,
        )

        log_security_event(
            target,
            SecurityAuditLog.EventType.FORCE_RESET_ISSUED,
            f"Redefinição obrigatória de senha e novo link de ativação disparados por {request.user.get_username()}.",
            request=request,
        )
        request.session["onboarding_credential_flash"] = {
            "mode": "invite_link",
            "username": target.username,
            "value": activation_url,
        }
        messages.success(
            request,
            f"Novo link de ativação/redefinição (24h) gerado para '{target.username}'.",
        )
        return redirect("users:list")
