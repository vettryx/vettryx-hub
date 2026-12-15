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
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import login as auth_login
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.core.cache import cache
from django.core.mail import send_mail
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import FormView
from django_otp import login as otp_login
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

from security.forms import RecoveryRequestForm, RecoveryVerifyOTPForm
from security.models import SecurityAuditLog, SecurityRecoveryRequest, WebAuthnCredential
from security.services import (
    clear_user_mfa_and_passkeys,
    extract_client_ip,
    invalidate_other_user_sessions,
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
