"""
==============================================================================
Módulo: Testes Automatizados de Segurança Avançada (Security Tests)
Caminho: apps/security/tests.py
==============================================================================

Cobre Passkeys/WebAuthn (cadastro, login Staff/Portal, sign_count anti-clonagem),
esquecimento de senha preservando 2FA/Passkeys, recuperação com quarentena de 48h
(OTP, 3 erros, bloqueio antes do cooldown, cancelamento em 1 clique e conclusão),
comando CLI `reset_user_2fa` e renderização das telas de segurança.
"""

import io
import json
import re
import time
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from clients.models import Client
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice
from portal.models import ClientUser
from rest_framework import status
from webauthn.helpers import bytes_to_base64url

from security.models import SecurityAuditLog, SecurityRecoveryRequest, WebAuthnCredential
from security.views import (
    SESSION_AUTH_CHALLENGE,
    SESSION_AUTH_EXPIRES,
    SESSION_REG_CHALLENGE,
    SESSION_REG_EXPIRES,
)

User = get_user_model()


class WebAuthnPasskeyFlowTests(TestCase):
    """Cobre registro, login (Staff e Portal), OTP session, anti-clonagem e remoção de Passkeys."""

    def setUp(self):
        self.staff_user = User.objects.create_user(
            username="passkey_staff",
            email="staff@vettryx.com.br",
            is_staff=True,
        )
        self.portal_client = Client.objects.create(name="Empresa Passkey")
        self.portal_user = User.objects.create_user(
            username="passkey_client",
            email="cliente@empresa.com.br",
            is_staff=False,
        )
        ClientUser.objects.create(
            user=self.portal_user,
            client=self.portal_client,
            role=ClientUser.Role.OWNER,
        )

    def test_register_options_verify_and_delete_passkey_and_reject_expired_challenge(self):
        self.client.force_login(self.staff_user)

        opt_resp = self.client.post(
            reverse("security:passkey_register_options"),
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(opt_resp.status_code, status.HTTP_200_OK)
        opt_data = opt_resp.json()
        self.assertIn("challenge", opt_data)
        self.assertIn(SESSION_REG_CHALLENGE, self.client.session)

        raw_cred_id = b"cred-id-bitwarden-001"
        raw_pub_key = b"public-key-cose-bytes-001"
        mock_verified = SimpleNamespace(
            credential_id=raw_cred_id,
            credential_public_key=raw_pub_key,
            sign_count=1,
            aaguid="00000000-0000-0000-0000-000000000001",
        )

        with patch("security.views.webauthn.verify_registration_response", return_value=mock_verified):
            verify_resp = self.client.post(
                reverse("security:passkey_register_verify"),
                data=json.dumps(
                    {
                        "name": "Bitwarden Desktop",
                        "credential": {
                            "id": bytes_to_base64url(raw_cred_id),
                            "response": {"transports": ["internal", "hybrid"]},
                        },
                    }
                ),
                content_type="application/json",
            )

        self.assertEqual(verify_resp.status_code, status.HTTP_201_CREATED)
        cred = WebAuthnCredential.objects.get(user=self.staff_user)
        self.assertEqual(cred.name, "Bitwarden Desktop")
        self.assertEqual(cred.credential_id, bytes_to_base64url(raw_cred_id))
        self.assertEqual(cred.transports, ["internal", "hybrid"])
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.staff_user,
                event_type=SecurityAuditLog.EventType.PASSKEY_REGISTERED,
            ).exists()
        )

        # Challenge já foi consumido (single-use) -> segunda tentativa retorna 400
        replay_resp = self.client.post(
            reverse("security:passkey_register_verify"),
            data=json.dumps({"name": "Replay", "credential": {"id": "abc"}}),
            content_type="application/json",
        )
        self.assertEqual(replay_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Challenge expirado na sessão -> retorna 400
        session = self.client.session
        session[SESSION_REG_CHALLENGE] = bytes_to_base64url(b"expired-challenge")
        session[SESSION_REG_EXPIRES] = time.time() - 5
        session.save()
        expired_resp = self.client.post(
            reverse("security:passkey_register_verify"),
            data=json.dumps({"name": "Expirada", "credential": {"id": "abc"}}),
            content_type="application/json",
        )
        self.assertEqual(expired_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Remoção da Passkey pelo próprio usuário
        del_resp = self.client.post(
            reverse("security:passkey_delete", args=[cred.pk]),
            follow=True,
        )
        self.assertEqual(del_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(WebAuthnCredential.objects.filter(pk=cred.pk).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.staff_user,
                event_type=SecurityAuditLog.EventType.PASSKEY_REMOVED,
            ).exists()
        )

    def test_passkey_login_authenticates_staff_and_portal_users_with_otp_session(self):
        # 1. Staff com TOTP + Passkey -> login autentica, marca OTP e redireciona para /
        TOTPDevice.objects.create(user=self.staff_user, name="default", confirmed=True)
        staff_cred_id = bytes_to_base64url(b"staff-passkey-id")
        staff_cred = WebAuthnCredential.objects.create(
            user=self.staff_user,
            name="iPhone Staff",
            credential_id=staff_cred_id,
            public_key=bytes_to_base64url(b"staff-pub-key"),
            sign_count=2,
        )

        opt_resp = self.client.post(
            reverse("security:passkey_login_options"),
            data=json.dumps({"username": "passkey_staff"}),
            content_type="application/json",
        )
        self.assertEqual(opt_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(opt_resp.json()["allowCredentials"]), 1)

        with patch(
            "security.views.webauthn.verify_authentication_response",
            return_value=SimpleNamespace(new_sign_count=3),
        ):
            verify_resp = self.client.post(
                reverse("security:passkey_login_verify"),
                data=json.dumps({"credential": {"id": staff_cred_id, "rawId": staff_cred_id}}),
                content_type="application/json",
            )

        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(verify_resp.json()["redirect_url"], reverse("common:dashboard"))
        staff_cred.refresh_from_db()
        self.assertEqual(staff_cred.sign_count, 3)
        self.assertIsNotNone(staff_cred.last_used_at)

        dash_resp = self.client.get(reverse("common:dashboard"))
        self.assertEqual(dash_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(dash_resp.wsgi_request.user.is_verified())

        # 2. Cliente do Portal (discoverable credential sem username) -> redireciona para /portal/
        self.client.logout()
        portal_cred_id = bytes_to_base64url(b"portal-passkey-id")
        WebAuthnCredential.objects.create(
            user=self.portal_user,
            name="Windows Hello",
            credential_id=portal_cred_id,
            public_key=bytes_to_base64url(b"portal-pub-key"),
            sign_count=0,
        )

        opt_portal = self.client.post(
            reverse("security:passkey_login_options"),
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(opt_portal.status_code, status.HTTP_200_OK)

        with patch(
            "security.views.webauthn.verify_authentication_response",
            return_value=SimpleNamespace(new_sign_count=1),
        ):
            verify_portal = self.client.post(
                reverse("security:passkey_login_verify"),
                data=json.dumps({"credential": {"id": portal_cred_id, "rawId": portal_cred_id}}),
                content_type="application/json",
            )

        self.assertEqual(verify_portal.status_code, status.HTTP_200_OK)
        self.assertEqual(verify_portal.json()["redirect_url"], reverse("portal:dashboard"))

    def test_passkey_login_blocks_sign_count_regression_cloning(self):
        cred_id = bytes_to_base64url(b"cloned-passkey-id")
        WebAuthnCredential.objects.create(
            user=self.staff_user,
            name="YubiKey Suspeita",
            credential_id=cred_id,
            public_key=bytes_to_base64url(b"cloned-pub-key"),
            sign_count=10,
        )

        session = self.client.session
        session[SESSION_AUTH_CHALLENGE] = bytes_to_base64url(b"clone-challenge")
        session[SESSION_AUTH_EXPIRES] = time.time() + 60
        session.save()

        with patch(
            "security.views.webauthn.verify_authentication_response",
            return_value=SimpleNamespace(new_sign_count=9),
        ):
            resp = self.client.post(
                reverse("security:passkey_login_verify"),
                data=json.dumps({"credential": {"id": cred_id, "rawId": cred_id}}),
                content_type="application/json",
            )

        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.staff_user,
                event_type=SecurityAuditLog.EventType.PASSKEY_CLONE_SUSPECTED,
            ).exists()
        )


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordResetRecoveryAndCLITests(TestCase):
    """Cobre reset de senha blindado, recuperação com quarentena de 48h e CLI reset_user_2fa."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.initial_password = f"Vettryx#Init{uuid.uuid4().hex[:6]}"
        self.user = User.objects.create_user(
            username="recovery_user",
            email="recovery@vettryx.com.br",
            password=self.initial_password,
            is_staff=True,
        )
        self.totp = TOTPDevice.objects.create(user=self.user, name="default", confirmed=True)
        static_dev = StaticDevice.objects.create(user=self.user, name="backup", confirmed=True)
        StaticToken.objects.create(device=static_dev, token=StaticToken.random_token())
        self.passkey = WebAuthnCredential.objects.create(
            user=self.user,
            name="Notebook Dell",
            credential_id=bytes_to_base64url(b"rec-cred-id"),
            public_key=bytes_to_base64url(b"rec-pub-key"),
            sign_count=1,
        )

    def test_password_reset_preserves_2fa_and_passkeys_and_logs_audit(self):
        # E-mail inexistente não vaza status (redireciona igualmente para done)
        unknown_resp = self.client.post(
            reverse("security:password_reset"),
            data={"email": "naoexiste@vettryx.com.br"},
        )
        self.assertRedirects(unknown_resp, reverse("security:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

        # E-mail existente envia link de 15 min e registra auditoria
        reset_resp = self.client.post(
            reverse("security:password_reset"),
            data={"email": self.user.email},
        )
        self.assertRedirects(reset_resp, reverse("security:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.user,
                event_type=SecurityAuditLog.EventType.PASSWORD_RESET_REQUESTED,
            ).exists()
        )

        # Extrai URL de confirmação do e-mail enviado
        match = re.search(r"/account/password/reset/([^/\s]+)/([^/\s]+)/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        confirm_url = reverse(
            "security:password_reset_confirm",
            kwargs={"uidb64": match.group(1), "token": match.group(2)},
        )

        # Primeiro GET gera redirect interno do Django para set-password
        get_confirm = self.client.get(confirm_url, follow=True)
        self.assertEqual(get_confirm.status_code, status.HTTP_200_OK)

        new_password = f"Vettryx#Nova{uuid.uuid4().hex[:6]}"
        post_confirm = self.client.post(
            get_confirm.redirect_chain[-1][0],
            data={"new_password1": new_password, "new_password2": new_password},
        )
        self.assertRedirects(post_confirm, reverse("security:password_reset_complete"))

        # Senha alterada, mas 2FA e Passkeys permanecem 100% intactos!
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertTrue(TOTPDevice.objects.filter(user=self.user, confirmed=True).exists())
        self.assertTrue(WebAuthnCredential.objects.filter(user=self.user, is_active=True).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.user,
                event_type=SecurityAuditLog.EventType.PASSWORD_RESET_COMPLETED,
            ).exists()
        )

    def test_recovery_flow_otp_attempts_cooldown_cancel_and_complete(self):
        # 1. Passo 1: solicita recuperação com senha válida -> envia OTP de 6 dígitos
        req_resp = self.client.post(
            reverse("security:recovery_request"),
            data={
                "username_or_email": self.user.username,
                "current_password": self.initial_password,
            },
        )
        self.assertEqual(req_resp.status_code, status.HTTP_302_FOUND)
        rec1 = SecurityRecoveryRequest.objects.get(user=self.user)
        self.assertEqual(rec1.status, SecurityRecoveryRequest.Status.AWAITING_EMAIL)
        self.assertEqual(len(mail.outbox), 1)

        otp_match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(otp_match)
        valid_otp_1 = otp_match.group(1)
        # OTP nunca é salvo em texto puro
        self.assertNotEqual(rec1.email_otp_hash, valid_otp_1)

        # 2. 3 erros de OTP invalidam a solicitação automaticamente
        verify_url_1 = reverse("security:recovery_verify", args=[rec1.action_token])
        wrong_otp = "000000" if valid_otp_1 != "000000" else "999999"
        for _ in range(3):
            self.client.post(verify_url_1, data={"otp_code": wrong_otp})
        rec1.refresh_from_db()
        self.assertEqual(rec1.email_otp_attempts, 3)
        self.assertEqual(rec1.status, SecurityRecoveryRequest.Status.EXPIRED)

        # 3. Nova solicitação -> acerta OTP -> entra em quarentena e envia alerta urgente
        mail.outbox.clear()
        self.client.post(
            reverse("security:recovery_request"),
            data={
                "username_or_email": self.user.email,
                "current_password": self.initial_password,
            },
        )
        rec2 = SecurityRecoveryRequest.objects.filter(
            user=self.user,
            status=SecurityRecoveryRequest.Status.AWAITING_EMAIL,
        ).first()
        self.assertIsNotNone(rec2)
        valid_otp_2 = re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1)

        verify_resp = self.client.post(
            reverse("security:recovery_verify", args=[rec2.action_token]),
            data={"otp_code": valid_otp_2},
        )
        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        rec2.refresh_from_db()
        self.assertEqual(rec2.status, SecurityRecoveryRequest.Status.PENDING_COOLDOWN)
        self.assertIsNotNone(rec2.unlocks_at)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("URGENTE", mail.outbox[1].subject)

        # 4. Bloqueio de conclusão antes de unlocks_at
        complete_url_2 = reverse("security:recovery_complete", args=[rec2.action_token])
        early_post = self.client.post(complete_url_2)
        self.assertEqual(early_post.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(TOTPDevice.objects.filter(user=self.user).exists())
        self.assertTrue(WebAuthnCredential.objects.filter(user=self.user).exists())

        # 5. Cancelamento em 1 clique preserva dispositivos e registra auditoria
        cancel_resp = self.client.get(reverse("security:recovery_cancel", args=[rec2.action_token]))
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK)
        rec2.refresh_from_db()
        self.assertEqual(rec2.status, SecurityRecoveryRequest.Status.CANCELLED)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.user,
                event_type=SecurityAuditLog.EventType.RECOVERY_CANCELLED,
            ).exists()
        )

        # 6. Conclusão após expiração do cooldown limpa dispositivos e autentica
        rec3 = SecurityRecoveryRequest.objects.create(
            user=self.user,
            status=SecurityRecoveryRequest.Status.PENDING_COOLDOWN,
            email_otp_hash="hash-ok",
            email_otp_expires_at=timezone.now() - timedelta(hours=1),
            unlocks_at=timezone.now() - timedelta(minutes=1),
        )
        complete_resp = self.client.post(
            reverse("security:recovery_complete", args=[rec3.action_token]),
            follow=True,
        )
        self.assertEqual(complete_resp.status_code, status.HTTP_200_OK)
        rec3.refresh_from_db()
        self.assertEqual(rec3.status, SecurityRecoveryRequest.Status.COMPLETED)
        self.assertFalse(TOTPDevice.objects.filter(user=self.user).exists())
        self.assertFalse(StaticDevice.objects.filter(user=self.user).exists())
        self.assertFalse(WebAuthnCredential.objects.filter(user=self.user).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.user,
                event_type=SecurityAuditLog.EventType.RECOVERY_COMPLETED,
            ).exists()
        )

    def test_reset_user_2fa_management_command_and_security_views(self):
        # Tela de login mostra Passkey + links de recuperação
        login_resp = self.client.get(reverse("two_factor:login"))
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertContains(login_resp, "Entrar com Chave de Acesso (Passkey)")
        self.assertContains(login_resp, "Esqueci minha senha")
        self.assertContains(login_resp, "Perdi minha chave ou autenticador")

        # Perfil 2FA mostra Passkeys e Atividade Recente de Segurança
        self.client.force_login(self.user)
        profile_resp = self.client.get(reverse("two_factor:profile"))
        self.assertEqual(profile_resp.status_code, status.HTTP_200_OK)
        self.assertContains(profile_resp, "Chaves de Acesso (Passkeys)")
        self.assertContains(profile_resp, "Notebook Dell")
        self.assertContains(profile_resp, "Atividade Recente de Segurança")

        # Comando CLI reset_user_2fa limpa tudo e grava auditoria
        stdout = io.StringIO()
        call_command("reset_user_2fa", self.user.username, stdout=stdout)
        self.assertIn("resetada com sucesso", stdout.getvalue())
        self.assertFalse(TOTPDevice.objects.filter(user=self.user).exists())
        self.assertFalse(StaticDevice.objects.filter(user=self.user).exists())
        self.assertFalse(WebAuthnCredential.objects.filter(user=self.user).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.user,
                event_type=SecurityAuditLog.EventType.CLI_2FA_RESET,
            ).exists()
        )
