"""
==============================================================================
Módulo: Formulários de Releases (Releases Forms)
Caminho: apps/releases/forms.py
==============================================================================
"""

from django import forms
from modules.models import Module

from releases.models import Release

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"
FILE_CLASSES = (
    "block w-full text-xs ui-input rounded-xl px-3 py-2 "
    "file:mr-3 file:rounded-lg file:border-0 file:px-3 file:py-1.5 file:text-xs file:font-semibold"
)
CHECKBOX_CLASSES = "h-4 w-4 rounded accent-[var(--brand-accent)]"


class ReleaseForm(forms.ModelForm):
    class Meta:
        model = Release
        fields = [
            "module",
            "version",
            "channel",
            "package_file",
            "min_platform_version",
            "changelog",
            "is_published",
            "is_mandatory",
            "idle",
            "notes",
        ]
        widgets = {
            "module": forms.Select(attrs={"class": INPUT_CLASSES}),
            "version": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Ex.: 1.2.0 ou 1.2.0-rc.1"}
            ),
            "channel": forms.Select(attrs={"class": INPUT_CLASSES}),
            "package_file": forms.ClearableFileInput(
                attrs={"class": FILE_CLASSES, "accept": ".zip,.tar.gz,.tgz"}
            ),
            "min_platform_version": forms.TextInput(
                attrs={"class": INPUT_CLASSES, "placeholder": "Ex.: WP 6.5 / PHP 8.2 ou Django 6.0"}
            ),
            "changelog": forms.Textarea(
                attrs={"class": INPUT_CLASSES, "rows": 5, "placeholder": "Descreva novidades e correções..."}
            ),
            "is_published": forms.CheckboxInput(attrs={"class": CHECKBOX_CLASSES}),
            "is_mandatory": forms.CheckboxInput(attrs={"class": CHECKBOX_CLASSES}),
            "idle": forms.Select(attrs={"class": INPUT_CLASSES}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["module"].queryset = (
            Module.objects.filter(idle=False).select_related("platform").order_by("name")
        )
