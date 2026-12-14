"""
==============================================================================
Módulo: Formulários (Common Forms)
Caminho: apps/common/forms.py
==============================================================================

Formulários web compartilhados, incluindo a personalização do tema White-Label
(`BrandThemeForm`).
"""

from django import forms

from common.models import BrandTheme

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"
FILE_CLASSES = (
    "block w-full text-xs ui-input rounded-xl px-3 py-2 "
    "file:mr-3 file:rounded-lg file:border-0 file:px-3 file:py-1.5 file:text-xs file:font-semibold"
)


class BrandThemeForm(forms.ModelForm):
    """Formulário para edição dos Design Tokens e arquivos de marca."""

    class Meta:
        model = BrandTheme
        fields = [
            "brand_name",
            "primary_color",
            "accent_color",
            "secondary_color",
            "surface_color",
            "muted_color",
            "default_mode",
            "logo_light",
            "logo_dark",
            "favicon",
            "notes",
        ]
        widgets = {
            "brand_name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "primary_color": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "maxlength": 7, "placeholder": "#023047"}
            ),
            "accent_color": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "maxlength": 7, "placeholder": "#39E74F"}
            ),
            "secondary_color": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "maxlength": 7, "placeholder": "#00C2FF"}
            ),
            "surface_color": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "maxlength": 7, "placeholder": "#F0F8FF"}
            ),
            "muted_color": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "maxlength": 7, "placeholder": "#64748B"}
            ),
            "default_mode": forms.Select(attrs={"class": INPUT_CLASSES}),
            "logo_light": forms.ClearableFileInput(attrs={"class": FILE_CLASSES}),
            "logo_dark": forms.ClearableFileInput(attrs={"class": FILE_CLASSES}),
            "favicon": forms.ClearableFileInput(attrs={"class": FILE_CLASSES}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }
