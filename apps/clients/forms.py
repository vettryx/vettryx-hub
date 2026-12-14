"""
==============================================================================
Módulo: Formulários de Clientes (Clients Forms)
Caminho: apps/clients/forms.py
==============================================================================
"""

from common.models import AuxContactType
from django import forms
from django.forms import inlineformset_factory

from clients.models import Client, ClientContact

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"


class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = [
            "name",
            "fantasy_name",
            "person_type",
            "cpf_cnpj",
            "rg_ie",
            "idle",
            "notes",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "fantasy_name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "person_type": forms.Select(attrs={"class": INPUT_CLASSES}),
            "cpf_cnpj": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Somente números ou com máscara"}
            ),
            "rg_ie": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "idle": forms.Select(attrs={"class": INPUT_CLASSES}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }


class ClientContactForm(forms.ModelForm):
    class Meta:
        model = ClientContact
        fields = ["contact_type", "value", "notes"]
        widgets = {
            "contact_type": forms.Select(attrs={"class": INPUT_CLASSES}),
            "value": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "E-mail ou telefone"}
            ),
            "notes": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Observação opcional"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["contact_type"].queryset = AuxContactType.objects.filter(idle=False).order_by(
            "name"
        )


ClientContactFormSet = inlineformset_factory(
    Client,
    ClientContact,
    form=ClientContactForm,
    extra=1,
    can_delete=True,
)
