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
            "is_international",
            "country",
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
            "legal_rep_same_as_client",
            "legal_rep_name",
            "legal_rep_cpf",
            "legal_rep_role",
            "legal_rep_email",
            "legal_rep_phone",
            "idle",
            "notes",
        ]
        widgets = {
            "is_international": forms.CheckboxInput(
                attrs={"class": "h-4 w-4 rounded accent-current"}
            ),
            "country": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Ex.: Brasil, Estados Unidos, Portugal"}
            ),
            "name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "fantasy_name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "person_type": forms.Select(attrs={"class": INPUT_CLASSES}),
            "cpf_cnpj": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "00.000.000/0000-00",
                    "data-mask": "cpf-cnpj",
                    "maxlength": 30,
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
                    "placeholder": "Ex.: 30130-000",
                    "data-mask": "cep",
                    "data-address-cep": "true",
                    "maxlength": 20,
                }
            ),
            "street": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "autocomplete": "off",
                    "data-address-street": "true",
                    "placeholder": "Digite o nome da rua ou busque pelo CEP",
                }
            ),
            "number": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "complement": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "neighborhood": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "city": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "state": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "data-mask": "uf",
                    "maxlength": 100,
                    "placeholder": "MG",
                }
            ),
            "legal_rep_same_as_client": forms.CheckboxInput(
                attrs={"class": "h-4 w-4 rounded accent-current"}
            ),
            "legal_rep_name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "legal_rep_cpf": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "000.000.000-00",
                    "data-mask": "cpf",
                    "maxlength": 30,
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

    def clean_phone(self):
        return _normalize_masked_phone(self.cleaned_data.get("phone") or "")

    def clean_legal_rep_phone(self):
        return _normalize_masked_phone(self.cleaned_data.get("legal_rep_phone") or "")

    def _clean_brazilian_fields(
        self,
        cleaned: dict,
        *,
        person_type: str,
        same_as_client: bool,
    ) -> None:
        raw_doc = (cleaned.get("cpf_cnpj") or "").strip()
        raw_cep = (cleaned.get("cep") or "").strip()
        raw_state = (cleaned.get("state") or "").strip()
        raw_rep_cpf = (cleaned.get("legal_rep_cpf") or "").strip()

        cleaned["country"] = "Brasil"
        cleaned["cpf_cnpj"] = None
        if raw_doc:
            doc_digits = re.sub(r"\D", "", raw_doc)
            if len(doc_digits) not in (CPF_LENGTH, CNPJ_LENGTH):
                self.add_error(
                    "cpf_cnpj",
                    "Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.",
                )
            else:
                cleaned["cpf_cnpj"] = doc_digits

        cleaned["cep"] = ""
        if raw_cep:
            cep_digits = re.sub(r"\D", "", raw_cep)
            if len(cep_digits) != CEP_LENGTH or cep_digits == "00000000":
                self.add_error("cep", "Informe um CEP válido com 8 dígitos.")
            else:
                cleaned["cep"] = cep_digits

        cleaned["state"] = re.sub(r"[^A-Za-z]", "", raw_state).upper()[:2]

        cleaned["legal_rep_cpf"] = ""
        if raw_rep_cpf and not (person_type == "F" and same_as_client):
            rep_digits = re.sub(r"\D", "", raw_rep_cpf)
            if len(rep_digits) != CPF_LENGTH:
                self.add_error("legal_rep_cpf", "Informe um CPF válido com 11 dígitos.")
            else:
                cleaned["legal_rep_cpf"] = rep_digits

    def clean(self):
        cleaned = super().clean()
        is_intl = bool(cleaned.get("is_international"))
        person_type = cleaned.get("person_type") or "J"
        same_as_client = bool(cleaned.get("legal_rep_same_as_client"))

        if is_intl:
            cleaned["cpf_cnpj"] = (cleaned.get("cpf_cnpj") or "").strip() or None
            cleaned["cep"] = (cleaned.get("cep") or "").strip()
            cleaned["state"] = (cleaned.get("state") or "").strip()
            cleaned["legal_rep_cpf"] = (cleaned.get("legal_rep_cpf") or "").strip()
            cleaned["country"] = (cleaned.get("country") or "").strip()
        else:
            self._clean_brazilian_fields(
                cleaned,
                person_type=person_type,
                same_as_client=same_as_client,
            )

        # Espelhamento garantido no backend para Titular Pessoa Física
        if person_type == "F" and same_as_client:
            cleaned["legal_rep_name"] = (cleaned.get("name") or "").strip()
            cleaned["legal_rep_cpf"] = cleaned.get("cpf_cnpj") or ""
            cleaned["legal_rep_email"] = (cleaned.get("email") or "").strip()
            cleaned["legal_rep_phone"] = cleaned.get("phone") or ""
            if not (cleaned.get("legal_rep_role") or "").strip():
                cleaned["legal_rep_role"] = "Titular / Contratante"
        elif person_type != "F":
            cleaned["legal_rep_same_as_client"] = False

        return cleaned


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
