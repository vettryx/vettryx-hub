"""
==============================================================================
Módulo: Formulários de Clientes (Clients Forms)
Caminho: apps/clients/forms.py
==============================================================================
"""

import re

from common.models import AuxContactType
from django import forms
from django.forms import inlineformset_factory

from clients.models import CEP_LENGTH, CNPJ_LENGTH, CPF_LENGTH, Client, ClientContact

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"
BR_LANDLINE_DIGITS = 10
BR_MOBILE_DIGITS = 11


def _normalize_masked_phone(raw: str) -> str:
    """Limpa espaços extras e valida telefones mascarados nacionais/internacionais."""
    text = (raw or "").strip()
    if not text:
        return ""
    if text.startswith("+"):
        digits = re.sub(r"\D", "", text)
        return f"+{digits}" if digits else ""
    digits = re.sub(r"\D", "", text)
    if len(digits) == BR_LANDLINE_DIGITS:
        return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
    if len(digits) == BR_MOBILE_DIGITS:
        return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
    return text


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
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "00.000.000/0000-00",
                    "data-mask": "cpf-cnpj",
                    "maxlength": 18,
                    "inputmode": "numeric",
                }
            ),
            "rg_ie": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "municipal_registration": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "tax_regime": forms.Select(attrs={"class": INPUT_CLASSES}),
            "email": forms.EmailInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "contato@empresa.com.br"}
            ),
            "phone": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "(31) 99999-9999",
                    "data-mask": "phone",
                    "maxlength": 22,
                    "inputmode": "tel",
                }
            ),
            "website": forms.URLInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "https://empresa.com.br"}
            ),
            "cep": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "00000-000",
                    "data-mask": "cep",
                    "maxlength": 9,
                    "inputmode": "numeric",
                }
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
                attrs={
                    "class": f"{INPUT_CLASSES} uppercase",
                    "data-mask": "uf",
                    "maxlength": 2,
                    "placeholder": "MG",
                }
            ),
            "legal_rep_name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "legal_rep_cpf": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "000.000.000-00",
                    "data-mask": "cpf",
                    "maxlength": 14,
                    "inputmode": "numeric",
                }
            ),
            "legal_rep_role": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Ex.: Sócio-Administrador"}
            ),
            "legal_rep_email": forms.EmailInput(attrs={"class": INPUT_CLASSES}),
            "legal_rep_phone": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "(31) 99999-9999",
                    "data-mask": "phone",
                    "maxlength": 22,
                    "inputmode": "tel",
                }
            ),
            "idle": forms.Select(attrs={"class": INPUT_CLASSES}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }

    def clean_cpf_cnpj(self):
        raw = (self.cleaned_data.get("cpf_cnpj") or "").strip()
        if not raw:
            return None
        digits = re.sub(r"\D", "", raw)
        if len(digits) not in (CPF_LENGTH, CNPJ_LENGTH):
            raise forms.ValidationError("Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.")
        return digits

    def clean_cep(self):
        raw = (self.cleaned_data.get("cep") or "").strip()
        if not raw:
            return ""
        digits = re.sub(r"\D", "", raw)
        if len(digits) != CEP_LENGTH:
            raise forms.ValidationError("Informe um CEP válido com 8 dígitos.")
        return digits

    def clean_state(self):
        raw = (self.cleaned_data.get("state") or "").strip()
        return re.sub(r"[^A-Za-z]", "", raw).upper()[:2]

    def clean_legal_rep_cpf(self):
        raw = (self.cleaned_data.get("legal_rep_cpf") or "").strip()
        if not raw:
            return ""
        digits = re.sub(r"\D", "", raw)
        if len(digits) != CPF_LENGTH:
            raise forms.ValidationError("Informe um CPF válido com 11 dígitos.")
        return digits

    def clean_phone(self):
        return _normalize_masked_phone(self.cleaned_data.get("phone") or "")

    def clean_legal_rep_phone(self):
        return _normalize_masked_phone(self.cleaned_data.get("legal_rep_phone") or "")


class ClientContactForm(forms.ModelForm):
    class Meta:
        model = ClientContact
        fields = ["contact_type", "value", "notes"]
        widgets = {
            "contact_type": forms.Select(
                attrs={"class": INPUT_CLASSES, "data-contact-type-select": ""}
            ),
            "value": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "E-mail ou telefone",
                    "data-contact-value-input": "",
                }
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

    def clean(self):
        cleaned = super().clean()
        contact_type = cleaned.get("contact_type")
        raw_value = (cleaned.get("value") or "").strip()
        if not contact_type or not raw_value:
            return cleaned

        category = contact_type.resolve_category()
        if category == AuxContactType.ContactCategory.EMAIL:
            cleaned["value"] = raw_value.lower()
        elif category == AuxContactType.ContactCategory.PHONE_BR:
            digits = re.sub(r"\D", "", raw_value)
            if digits:
                if len(digits) <= BR_MOBILE_DIGITS:
                    digits = f"55{digits}"
                cleaned["value"] = f"+{digits}"
        elif category == AuxContactType.ContactCategory.PHONE_INTL:
            digits = re.sub(r"\D", "", raw_value)
            if digits:
                cleaned["value"] = f"+{digits}"
        else:
            cleaned["value"] = raw_value
        return cleaned


ClientContactFormSet = inlineformset_factory(
    Client,
    ClientContact,
    form=ClientContactForm,
    extra=1,
    can_delete=False,
)
