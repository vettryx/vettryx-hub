"""
==============================================================================
Módulo: Formulários do Portal do Cliente (Portal Forms)
Caminho: apps/portal/forms.py
==============================================================================
"""

from django import forms
from django.contrib.auth import get_user_model
from security.forms import ONBOARDING_MODE_CHOICES

from portal.models import ClientUser

User = get_user_model()
INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"


class ClientPortalUserCreateForm(forms.Form):
    """
    Formulário staff Zero-Knowledge para criar um acesso de cliente ao Portal (`/portal/`).
    Sem campos manuais de senha: usa Link Único de Ativação (24h) ou Senha Temporária PCI DSS.
    """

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
    activation_mode = forms.ChoiceField(
        label="Modo de Ativação",
        choices=ONBOARDING_MODE_CHOICES,
        initial="invite_link",
        widget=forms.Select(attrs={"class": INPUT_CLASSES}),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Já existe um usuário cadastrado com este nome de login.")
        return username
