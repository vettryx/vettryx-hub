"""
==============================================================================
Comando de Emergência CLI: reset_user_2fa
Caminho: apps/common/management/commands/reset_user_2fa.py
==============================================================================

Remove dispositivos TOTP, códigos de backup (StaticDevice) e Passkeys
(WebAuthnCredential) de uma conta específica e grava evento em SecurityAuditLog.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from security.models import SecurityAuditLog
from security.services import clear_user_mfa_and_passkeys, log_security_event

User = get_user_model()


class Command(BaseCommand):
    help = "Remove dispositivos 2FA (TOTP/Backup) e Passkeys (WebAuthn) de um usuário."

    def add_arguments(self, parser):
        parser.add_argument(
            "username",
            type=str,
            help="Nome de usuário (username) cuja proteção 2FA/Passkeys será resetada.",
        )

    def handle(self, *args, **options):
        username = options["username"].strip()
        user = User.objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"Usuário '{username}' não encontrado.")

        counts = clear_user_mfa_and_passkeys(user)
        log_security_event(
            user,
            SecurityAuditLog.EventType.CLI_2FA_RESET,
            (
                f"Reset de emergência via CLI: {counts['totp']} TOTP, "
                f"{counts['static']} Backup e {counts['passkeys']} Passkey(s) removidos."
            ),
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Segurança 2FA/Passkeys resetada com sucesso para '{user.username}' "
                f"(TOTP={counts['totp']}, Backup={counts['static']}, Passkeys={counts['passkeys']})."
            )
        )
