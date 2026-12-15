"""
==============================================================================
Módulo: Formulários de Recuperação de Conta (Security Forms)
Caminho: apps/security/forms.py
==============================================================================
"""

from django import forms

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"
OTP_CODE_LENGTH = 6


class RecoveryRequestForm(forms.Form):
    """Passo 1 da recuperação: valida usuário/e-mail e senha atual."""

    username_or_email = forms.CharField(
        max_length=150,
        label="Usuário ou E-mail",
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASSES,
                "placeholder": "seu.usuario ou email@empresa.com.br",
                "autocomplete": "username",
            }
        ),
    )
    current_password = forms.CharField(
        label="Senha Atual",
        widget=forms.PasswordInput(
            attrs={
                "class": INPUT_CLASSES,
                "placeholder": "Informe sua senha atual",
                "autocomplete": "current-password",
            }
        ),
    )


class RecoveryVerifyOTPForm(forms.Form):
    """Passo 2 da recuperação: confirma o código numérico de 6 dígitos enviado por e-mail."""

    otp_code = forms.CharField(
        max_length=6,
        min_length=6,
        label="Código de 6 dígitos",
        widget=forms.TextInput(
            attrs={
                "class": f"{INPUT_CLASSES} font-mono text-center tracking-widest text-base",
                "placeholder": "000000",
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
            }
        ),
    )

    def clean_otp_code(self):
        value = (self.cleaned_data.get("otp_code") or "").strip()
        if not value.isdigit() or len(value) != OTP_CODE_LENGTH:
            raise forms.ValidationError(
                f"Informe exatamente os {OTP_CODE_LENGTH} dígitos numéricos enviados por e-mail."
            )
        return value
