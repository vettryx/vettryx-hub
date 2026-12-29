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
import tempfile
import time
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from clients.models import Client
from common.validators import PCIPasswordComplexityValidator
from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice
from PIL import Image
from portal.models import ClientUser
from rest_framework import status
from webauthn.helpers import bytes_to_base64url

from security.models import (
    PasswordHistory,
    SecurityAuditLog,
    SecurityRecoveryRequest,
    UserSecurityState,
    WebAuthnCredential,
    record_and_validate_password_history,
)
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


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PCIPasswordProfileAndUsersManagementTests(TestCase):
    """Cobre Política de Senhas Fortes, PasswordHistory, ForcePasswordChangeMiddleware, Perfil e /users/."""

    def setUp(self):
        self.admin_pwd = f"Vettryx#Admin9{uuid.uuid4().hex[:6]}"
        self.admin_user = User.objects.create_superuser(
            username="pci_superadmin",
            email="admin@vettryx.com.br",
            password=self.admin_pwd,
        )

    def test_pci_validator_and_password_history_block_weak_and_reused_passwords(self):
        validator = PCIPasswordComplexityValidator()

        weak_cases = [
            "Curta#1a",              # < 12 chars
            "todasminusculas1!",     # sem maiúscula
            "TODASMAIUSCULAS1!",     # sem minúscula
            "SemDigitoForte!@#",     # sem número
            "SemSimboloForte123",    # sem símbolo especial
        ]
        for weak in weak_cases:
            with self.assertRaises(ValidationError):
                validator.validate(weak)

        validator.validate("SenhaForte#Sec2026!")

        # Histórico bloqueia reutilização das últimas 4 senhas e mantém exatamente 4 registros
        passwords = [f"Vettryx#Hist{idx}A!99" for idx in range(1, 6)]
        for pwd in passwords[:4]:
            record_and_validate_password_history(self.admin_user, pwd)
            self.admin_user.set_password(pwd)
            self.admin_user.save(update_fields=["password"])

        self.assertEqual(PasswordHistory.objects.filter(user=self.admin_user).count(), 4)
        with self.assertRaises(ValidationError):
            record_and_validate_password_history(self.admin_user, passwords[0])

        # 5ª senha nova é aceita e rotaciona o histórico mantendo 4
        record_and_validate_password_history(self.admin_user, passwords[4])
        self.assertEqual(PasswordHistory.objects.filter(user=self.admin_user).count(), 4)

    def test_force_password_change_middleware_redirects_and_releases_after_change(self):
        temp_pwd = f"Vettryx#Temp9{uuid.uuid4().hex[:6]}"
        staff = User.objects.create_user(
            username="forced_staff",
            email="forced@vettryx.com.br",
            password=temp_pwd,
            is_staff=True,
        )
        UserSecurityState.objects.create(user=staff, must_change_password=True)
        self.client.force_login(staff)

        # Bloqueia dashboard redirecionando para /account/password/change/
        blocked_resp = self.client.get(reverse("common:dashboard"))
        self.assertRedirects(
            blocked_resp,
            reverse("security:password_change"),
            fetch_redirect_response=False,
        )

        # /theme.css continua acessível
        self.assertEqual(
            self.client.get(reverse("common:theme_css")).status_code,
            status.HTTP_200_OK,
        )

        # Troca de senha libera o acesso e grava auditoria + histórico
        new_pwd = f"Vettryx#New9{uuid.uuid4().hex[:6]}!"
        change_resp = self.client.post(
            reverse("security:password_change"),
            data={
                "old_password": temp_pwd,
                "new_password1": new_pwd,
                "new_password2": new_pwd,
            },
        )
        self.assertRedirects(change_resp, reverse("security:password_change_done"))
        staff.security_state.refresh_from_db()
        self.assertFalse(staff.security_state.must_change_password)
        self.assertIsNotNone(staff.security_state.password_changed_at)
        self.assertEqual(PasswordHistory.objects.filter(user=staff).count(), 1)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=staff,
                event_type=SecurityAuditLog.EventType.PASSWORD_CHANGED,
            ).exists()
        )

        # Agora a dashboard abre normalmente (200)
        self.assertEqual(
            self.client.get(reverse("common:dashboard")).status_code,
            status.HTTP_200_OK,
        )

    def test_profile_requires_current_password_on_email_or_username_change(self):
        self.client.force_login(self.admin_user)
        profile_url = reverse("security:profile")

        # Alterar e-mail sem senha atual -> erro de formulário
        bad_resp = self.client.post(
            profile_url,
            data={
                "first_name": "André",
                "last_name": "Ventura",
                "username": self.admin_user.username,
                "email": "novo@vettryx.com.br",
                "current_password": "",
            },
        )
        self.assertEqual(bad_resp.status_code, status.HTTP_200_OK)
        self.assertIn("current_password", bad_resp.context["form"].errors)

        # Com senha atual correta -> atualiza e grava auditoria
        ok_resp = self.client.post(
            profile_url,
            data={
                "first_name": "André",
                "last_name": "Ventura",
                "username": self.admin_user.username,
                "email": "novo@vettryx.com.br",
                "current_password": self.admin_pwd,
            },
            follow=True,
        )
        self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
        self.admin_user.refresh_from_db()
        self.assertEqual(self.admin_user.email, "novo@vettryx.com.br")
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.admin_user,
                event_type=SecurityAuditLog.EventType.PROFILE_UPDATED,
            ).exists()
        )

    def test_users_management_invite_activation_and_anti_lockout(self):
        self.client.force_login(self.admin_user)

        # 1. Criação de staff via convite Zero-Knowledge
        create_resp = self.client.post(
            reverse("users:create"),
            data={
                "username": "equipe_dev",
                "email": "dev@vettryx.com.br",
                "first_name": "Dev",
                "last_name": "Vettryx",
                "is_staff": True,
                "activation_mode": "invite_link",
            },
            follow=True,
        )
        self.assertEqual(create_resp.status_code, status.HTTP_200_OK)
        self.assertContains(create_resp, "equipe_dev")
        self.assertEqual(len(mail.outbox), 1)

        invited = User.objects.get(username="equipe_dev")
        self.assertFalse(invited.has_usable_password())
        self.assertTrue(invited.security_state.is_pending_activation)

        # Extrai link de ativação do e-mail e conclui ativação com senha forte
        match = re.search(r"/account/activate/([^/\s]+)/([^/\s]+)/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        activate_url = reverse(
            "security:account_activate",
            kwargs={"uidb64": match.group(1), "token": match.group(2)},
        )

        self.client.logout()
        strong_pwd = f"Vettryx#Act9{uuid.uuid4().hex[:6]}!"
        act_resp = self.client.post(
            activate_url,
            data={"new_password1": strong_pwd, "new_password2": strong_pwd},
        )
        self.assertRedirects(act_resp, reverse("two_factor:profile"), fetch_redirect_response=False)
        invited.refresh_from_db()
        self.assertTrue(invited.check_password(strong_pwd))
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=invited,
                event_type=SecurityAuditLog.EventType.ACCOUNT_ACTIVATED,
            ).exists()
        )

        # 2. Trava anti-lockout: superusuário não consegue desativar a própria conta
        self.client.force_login(self.admin_user)
        self_toggle = self.client.post(
            reverse("users:toggle_active", args=[self.admin_user.pk]),
            follow=True,
        )
        self.assertEqual(self_toggle.status_code, status.HTTP_200_OK)
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)

        # Consegue inativar outro usuário normalmente
        other_toggle = self.client.post(
            reverse("users:toggle_active", args=[invited.pk]),
            follow=True,
        )
        self.assertEqual(other_toggle.status_code, status.HTTP_200_OK)
        invited.refresh_from_db()
        self.assertFalse(invited.is_active)

    def test_profile_loads_initial_data_and_supports_avatar_upload_and_delete(self):
        self.admin_user.first_name = "André"
        self.admin_user.last_name = "Ventura"
        self.admin_user.save(update_fields=["first_name", "last_name"])
        UserSecurityState.objects.update_or_create(
            user=self.admin_user,
            defaults={
                "job_title": "Arquiteto de Software",
                "phone": "(31) 99999-8888",
            },
        )

        self.client.force_login(self.admin_user)
        profile_url = reverse("security:profile")

        # 1. GET /account/profile/ deve preencher TODOS os campos iniciais no HTML
        get_resp = self.client.get(profile_url)
        self.assertContains(get_resp, 'class="vx-avatar-initials"')
        self.assertNotContains(get_resp, 'class="vx-topbar-avatar"')
        for component in ("vx-profile-header", "vx-profile-avatar", "vx-security-confirm-box", "vx-status-row"):
            self.assertContains(get_resp, f'class="{component}"')
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        form = get_resp.context["form"]
        self.assertEqual(form["first_name"].value(), "André")
        self.assertEqual(form["last_name"].value(), "Ventura")
        self.assertEqual(form["username"].value(), self.admin_user.username)
        self.assertEqual(form["email"].value(), "admin@vettryx.com.br")
        self.assertEqual(form["job_title"].value(), "Arquiteto de Software")
        self.assertEqual(form["phone"].value(), "(31) 99999-8888")
        self.assertContains(get_resp, 'value="André"')
        self.assertContains(get_resp, 'value="Arquiteto de Software"')
        self.assertContains(get_resp, 'value="(31) 99999-8888"')

        # 2. Upload e remoção de avatar (em MEDIA_ROOT temporário)
        img_buffer = io.BytesIO()
        Image.new("RGB", (64, 64), color=(2, 48, 71)).save(img_buffer, format="PNG")
        avatar_file = SimpleUploadedFile(
            "avatar_test.png",
            img_buffer.getvalue(),
            content_type="image/png",
        )

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload_resp = self.client.post(
                    profile_url,
                    data={
                        "first_name": "André",
                        "last_name": "Ventura",
                        "job_title": "CTO",
                        "phone": "(31) 98888-7777",
                        "username": self.admin_user.username,
                        "email": self.admin_user.email,
                        "avatar": avatar_file,
                    },
                    follow=True,
                )
                self.assertEqual(upload_resp.status_code, status.HTTP_200_OK)
                state = UserSecurityState.objects.get(user=self.admin_user)
                self.assertEqual(state.job_title, "CTO")
                self.assertEqual(state.phone, "(31) 98888-7777")
                self.assertTrue(bool(state.avatar))
                self.assertTrue(upload_resp.context["current_user_avatar_url"])
                self.assertContains(upload_resp, 'class="vx-topbar-avatar"')
                self.assertNotContains(upload_resp, 'class="vx-avatar-initials"')

                # Remoção imediata do avatar via AJAX
                del_resp = self.client.post(
                    reverse("security:profile_avatar_delete"),
                    HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                )
                self.assertEqual(del_resp.status_code, status.HTTP_200_OK)
                self.assertEqual(del_resp.json()["status"], "ok")
                self.assertTrue(del_resp.json()["removed"])
                state.refresh_from_db()
                self.assertFalse(bool(state.avatar))

    def test_profile_lists_and_revokes_other_active_sessions(self):
        self.client.force_login(self.admin_user)
        profile_url = reverse("security:profile")

        other_session = SessionStore()
        other_session["_auth_user_id"] = str(self.admin_user.pk)
        other_session["_auth_user_backend"] = "django.contrib.auth.backends.ModelBackend"
        other_session.create()
        other_key = other_session.session_key
        current_key = self.client.session.session_key

        self.assertTrue(Session.objects.filter(session_key=other_key).exists())
        profile_with_sessions = self.client.get(profile_url)
        self.assertEqual(profile_with_sessions.context["other_sessions_count"], 1)
        self.assertContains(profile_with_sessions, "Sessão Atual")

        revoke_resp = self.client.post(
            reverse("security:profile_sessions_revoke"),
            follow=True,
        )
        self.assertEqual(revoke_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(Session.objects.filter(session_key=other_key).exists())
        self.assertTrue(Session.objects.filter(session_key=current_key).exists())
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=self.admin_user,
                event_type=SecurityAuditLog.EventType.SESSIONS_REVOKED,
            ).exists()
        )
