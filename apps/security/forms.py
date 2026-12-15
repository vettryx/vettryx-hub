"""
==============================================================================
Módulo: Formulários de Recuperação de Conta (Security Forms)
Caminho: apps/security/forms.py
==============================================================================
"""

import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.hashers import check_password
from django.contrib.auth.password_validation import validate_password

from security.models import DEFAULT_PASSWORD_HISTORY_LIMIT, PasswordHistory

User = get_user_model()
INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"
OTP_CODE_LENGTH = 6

ONBOARDING_MODE_CHOICES = (
    ("invite_link", "Link Único de Ativação por E-mail (Recomendado — Zero-Knowledge, 24h)"),
    ("temp_password", "Senha Temporária Forte (16 caracteres, troca obrigatória no 1º login)"),
)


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


class HubPasswordChangeForm(PasswordChangeForm):
    """Formulário de troca de senha com bloqueio de reutilização das últimas 4 senhas."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = INPUT_CLASSES

    def clean(self):
        cleaned_data = super().clean()
        password2 = cleaned_data.get("new_password2")
        if password2:
            reuse_msg = (
                f"Você não pode reutilizar nenhuma das últimas {DEFAULT_PASSWORD_HISTORY_LIMIT} senhas."
            )
            if self.user.password and check_password(password2, self.user.password):
                self.add_error("new_password2", reuse_msg)
                return cleaned_data
            recent = PasswordHistory.objects.filter(user=self.user).order_by("-created_at", "-pk")[
                :DEFAULT_PASSWORD_HISTORY_LIMIT
            ]
            for entry in recent:
                if check_password(password2, entry.password_hash):
                    self.add_error("new_password2", reuse_msg)
                    break
        return cleaned_data


class AccountActivateForm(forms.Form):
    """Formulário público de ativação de conta por convite (Zero-Knowledge)."""

    new_password1 = forms.CharField(
        label="Nova Senha Forte",
        widget=forms.PasswordInput(
            attrs={
                "class": INPUT_CLASSES,
                "autocomplete": "new-password",
                "placeholder": "Mínimo 12 caracteres com maiúscula, minúscula, número e símbolo",
            }
        ),
    )
    new_password2 = forms.CharField(
        label="Confirmar Nova Senha",
        widget=forms.PasswordInput(
            attrs={
                "class": INPUT_CLASSES,
                "autocomplete": "new-password",
                "placeholder": "Repita a nova senha",
            }
        ),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        pwd1 = cleaned.get("new_password1")
        pwd2 = cleaned.get("new_password2")
        if pwd1 and pwd2 and pwd1 != pwd2:
            self.add_error("new_password2", "As senhas informadas não conferem.")
            return cleaned
        if pwd1:
            try:
                validate_password(pwd1, user=self.user)
            except forms.ValidationError as exc:
                self.add_error("new_password1", exc)
        return cleaned


MAX_AVATAR_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


class UserProfileForm(forms.Form):
    """Formulário Meu Perfil exigindo senha atual ao alterar e-mail ou username."""

    avatar = forms.ImageField(
        label="Foto de Perfil",
        required=False,
        widget=forms.FileInput(
            attrs={
                "accept": "image/png,image/jpeg,image/webp,image/gif",
                "class": "sr-only",
            }
        ),
    )
    first_name = forms.CharField(
        label="Nome",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "placeholder": "Seu nome"}),
    )
    last_name = forms.CharField(
        label="Sobrenome",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "placeholder": "Seu sobrenome"}),
    )
    job_title = forms.CharField(
        label="Cargo / Função",
        max_length=120,
        required=False,
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASSES, "placeholder": "Ex.: Engenheiro de Software"}
        ),
    )
    phone = forms.CharField(
        label="Telefone / WhatsApp",
        max_length=30,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASSES,
                "placeholder": "(31) 99999-9999",
                "data-mask": "phone",
                "maxlength": 22,
                "inputmode": "tel",
            }
        ),
    )
    username = forms.CharField(
        label="Usuário de Login",
        min_length=3,
        max_length=150,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES}),
    )
    email = forms.EmailField(
        label="E-mail",
        widget=forms.EmailInput(attrs={"class": INPUT_CLASSES}),
    )
    current_password = forms.CharField(
        label="Senha Atual (obrigatória ao alterar usuário ou e-mail)",
        required=False,
        widget=forms.PasswordInput(
            attrs={
                "class": INPUT_CLASSES,
                "autocomplete": "current-password",
                "placeholder": "Informe sua senha atual se alterar usuário ou e-mail",
            }
        ),
    )

    def __init__(self, user, *args, security_state=None, **kwargs):
        self.user = user
        self.security_state = security_state
        initial = dict(kwargs.get("initial") or {})
        defaults = {
            "first_name": user.first_name or "",
            "last_name": user.last_name or "",
            "username": user.username or "",
            "email": user.email or "",
            "job_title": security_state.job_title if security_state else "",
            "phone": security_state.phone if security_state else "",
        }
        for key, value in defaults.items():
            initial.setdefault(key, value)
        kwargs["initial"] = initial
        super().__init__(*args, **kwargs)

    def clean_phone(self):
        raw = (self.cleaned_data.get("phone") or "").strip()
        if not raw:
            return ""
        if raw.startswith("+"):
            digits = re.sub(r"\D", "", raw)
            return f"+{digits}" if digits else ""
        digits = re.sub(r"\D", "", raw)
        br_landline_len = 10
        br_mobile_len = 11
        if len(digits) == br_landline_len:
            return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
        if len(digits) == br_mobile_len:
            return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
        return raw

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        if avatar and getattr(avatar, "size", 0) > MAX_AVATAR_SIZE_BYTES:
            raise forms.ValidationError("A foto de perfil deve ter no máximo 5 MB.")
        return avatar

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError("Este nome de usuário já está em uso.")
        return username

    def clean(self):
        cleaned = super().clean()
        new_username = (cleaned.get("username") or "").strip()
        new_email = (cleaned.get("email") or "").strip().lower()
        current_password = cleaned.get("current_password") or ""

        sensitive_changed = (
            new_username != self.user.username
            or new_email != (self.user.email or "").strip().lower()
        )
        cleaned["sensitive_changed"] = sensitive_changed

        if sensitive_changed:
            if not current_password:
                self.add_error(
                    "current_password",
                    "Informe sua senha atual para confirmar a alteração de usuário ou e-mail.",
                )
            elif not self.user.check_password(current_password):
                self.add_error("current_password", "Senha atual incorreta.")

        return cleaned


ProfileUpdateForm = UserProfileForm


class StaffUserCreateForm(forms.Form):
    """Criação de usuário da equipe com Onboarding Zero-Knowledge (sem senha manual)."""

    username = forms.CharField(
        label="Usuário de Login",
        min_length=3,
        max_length=150,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "autocomplete": "off"}),
    )
    email = forms.EmailField(
        label="E-mail Corporativo",
        widget=forms.EmailInput(attrs={"class": INPUT_CLASSES}),
    )
    first_name = forms.CharField(
        label="Nome",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES}),
    )
    last_name = forms.CharField(
        label="Sobrenome",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES}),
    )
    is_staff = forms.BooleanField(
        label="Acesso à Equipe Interna (Staff)",
        required=False,
        initial=True,
    )
    is_superuser = forms.BooleanField(
        label="Superusuário (Acesso Total)",
        required=False,
        initial=False,
    )
    activation_mode = forms.ChoiceField(
        label="Modo de Ativação da Conta",
        choices=ONBOARDING_MODE_CHOICES,
        initial="invite_link",
        widget=forms.Select(attrs={"class": INPUT_CLASSES}),
    )

    def __init__(self, actor, *args, **kwargs):
        self.actor = actor
        super().__init__(*args, **kwargs)
        if not actor.is_superuser:
            self.fields.pop("is_superuser", None)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Já existe um usuário com este nome de login.")
        return username


class StaffUserUpdateForm(forms.Form):
    """Edição de usuário da equipe com trava anti-lockout."""

    username = forms.CharField(
        label="Usuário de Login",
        min_length=3,
        max_length=150,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES}),
    )
    email = forms.EmailField(
        label="E-mail",
        widget=forms.EmailInput(attrs={"class": INPUT_CLASSES}),
    )
    first_name = forms.CharField(
        label="Nome",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES}),
    )
    last_name = forms.CharField(
        label="Sobrenome",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES}),
    )
    is_staff = forms.BooleanField(
        label="Acesso à Equipe Interna (Staff)",
        required=False,
    )
    is_superuser = forms.BooleanField(
        label="Superusuário (Acesso Total)",
        required=False,
    )

    def __init__(self, actor, target_user, *args, **kwargs):
        self.actor = actor
        self.target_user = target_user
        kwargs.setdefault(
            "initial",
            {
                "username": target_user.username,
                "email": target_user.email,
                "first_name": target_user.first_name,
                "last_name": target_user.last_name,
                "is_staff": target_user.is_staff,
                "is_superuser": target_user.is_superuser,
            },
        )
        super().__init__(*args, **kwargs)
        if not actor.is_superuser:
            self.fields.pop("is_superuser", None)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if (
            User.objects.filter(username__iexact=username)
            .exclude(pk=self.target_user.pk)
            .exists()
        ):
            raise forms.ValidationError("Este nome de usuário já está em uso.")
        return username

    def clean(self):
        cleaned = super().clean()
        new_is_staff = bool(cleaned.get("is_staff", False))
        new_is_superuser = (
            bool(cleaned.get("is_superuser", False))
            if self.actor.is_superuser
            else self.target_user.is_superuser
        )

        # Trava anti-lockout: não permite remover o próprio acesso staff/superuser
        if self.target_user.pk == self.actor.pk:
            if not new_is_staff:
                self.add_error("is_staff", "Você não pode remover o seu próprio acesso de equipe.")
            if self.actor.is_superuser and not new_is_superuser:
                self.add_error(
                    "is_superuser",
                    "Você não pode remover o privilégio de superusuário da própria conta.",
                )

        # Trava anti-lockout: não permite remover o último superusuário ativo
        if self.target_user.is_superuser and not new_is_superuser:
            other_supers = User.objects.filter(is_superuser=True, is_active=True).exclude(
                pk=self.target_user.pk
            )
            if not other_supers.exists():
                self.add_error(
                    "is_superuser",
                    "Não é possível remover o privilégio do último superusuário ativo do sistema.",
                )

        return cleaned
