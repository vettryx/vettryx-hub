"""
==============================================================================
Módulo: Formulários de Releases (Releases Forms)
Caminho: apps/releases/forms.py
==============================================================================
"""

from django import forms
from modules.models import Module

from releases.models import Release

INPUT_CLASSES = "vtx-input"
FILE_CLASSES = "vtx-file-input"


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
            "is_published": forms.CheckboxInput(),
            "is_mandatory": forms.CheckboxInput(),
            "idle": forms.Select(attrs={"class": INPUT_CLASSES}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["module"].queryset = (
            Module.objects.filter(idle=False).select_related("platform").order_by("name")
        )
