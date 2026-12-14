"""
==============================================================================
Módulo: Formulários de Licenças (Licenses Forms)
Caminho: apps/licenses/forms.py
==============================================================================
"""

from clients.models import Client
from django import forms

from licenses.models import License

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"


class LicenseForm(forms.ModelForm):
    expiration_date = forms.DateTimeField(
        required=False,
        label="Data de Expiração",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local", "class": INPUT_CLASSES},
        ),
    )

    class Meta:
        model = License
        fields = ["client", "site_url", "environment", "expiration_date", "idle", "notes"]
        widgets = {
            "client": forms.Select(attrs={"class": INPUT_CLASSES}),
            "site_url": forms.URLInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "https://site-do-cliente.com.br"}
            ),
            "environment": forms.Select(attrs={"class": INPUT_CLASSES}),
            "idle": forms.Select(attrs={"class": INPUT_CLASSES}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = Client.objects.filter(idle=False).order_by("name")
