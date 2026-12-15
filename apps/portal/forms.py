"""
==============================================================================
Módulo: Formulários do Portal do Cliente (Portal Forms)
Caminho: apps/portal/forms.py
==============================================================================
"""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from portal.models import ClientUser

User = get_user_model()
INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"


class ClientPortalUserCreateForm(forms.Form):
    """Formulário staff para criar um acesso de cliente ao Portal (`/portal/`)."""

    username = forms.CharField(
        label="Usuário de Acesso",
        min_length=3,
        max_length=150,
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASSES, "autocomplete": "off", "placeholder": "cliente.admin"}
        ),
    )
    email = forms.EmailField(
        label="E-mail",
        widget=forms.EmailInput(
            attrs={"class": INPUT_CLASSES, "placeholder": "contato@empresa.com.br"}
        ),
    )
    first_name = forms.CharField(
        label="Nome Completo / Responsável",
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "placeholder": "Nome do responsável"}),
    )
    role = forms.ChoiceField(
        label="Papel no Portal",
        choices=ClientUser.Role.choices,
        initial=ClientUser.Role.OWNER,
        widget=forms.Select(attrs={"class": INPUT_CLASSES}),
    )
    password = forms.CharField(
        label="Senha Inicial",
        widget=forms.PasswordInput(
            attrs={"class": INPUT_CLASSES, "autocomplete": "new-password", "placeholder": "Mínimo 8 caracteres"}
        ),
    )
    password_confirm = forms.CharField(
        label="Confirmar Senha",
        widget=forms.PasswordInput(
            attrs={"class": INPUT_CLASSES, "autocomplete": "new-password", "placeholder": "Repita a senha"}
        ),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Já existe um usuário cadastrado com este nome de login.")
        return username

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        password_confirm = cleaned.get("password_confirm")

        if password and password_confirm and password != password_confirm:
            self.add_error("password_confirm", "As senhas informadas não conferem.")
            return cleaned

        if password:
            try:
                validate_password(password)
            except forms.ValidationError as exc:
                self.add_error("password", exc)

        return cleaned
