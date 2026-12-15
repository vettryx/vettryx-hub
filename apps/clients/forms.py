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
            "municipal_registration",
            "tax_regime",
            "email",
            "phone",
            "website",
            "cep",
            "street",
            "number",
            "complement",
            "neighborhood",
            "city",
            "state",
            "legal_rep_name",
            "legal_rep_cpf",
            "legal_rep_role",
            "legal_rep_email",
            "legal_rep_phone",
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
            "municipal_registration": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "tax_regime": forms.Select(attrs={"class": INPUT_CLASSES}),
            "email": forms.EmailInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "contato@empresa.com.br"}
            ),
            "phone": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "(11) 99999-9999"}
            ),
            "website": forms.URLInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "https://empresa.com.br"}
            ),
            "cep": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "00000-000", "maxlength": 9}
            ),
            "street": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "autocomplete": "off",
                    "placeholder": "Digite o nome da rua ou busque pelo CEP",
                }
            ),
            "number": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "complement": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "neighborhood": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "city": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "state": forms.TextInput(
                attrs={"class": f"{INPUT_CLASSES} uppercase", "maxlength": 2, "placeholder": "SP"}
            ),
            "legal_rep_name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "legal_rep_cpf": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "000.000.000-00"}
            ),
            "legal_rep_role": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Ex.: Sócio-Administrador"}
            ),
            "legal_rep_email": forms.EmailInput(attrs={"class": INPUT_CLASSES}),
            "legal_rep_phone": forms.TextInput(attrs={"class": INPUT_CLASSES}),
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
    can_delete=False,
)
