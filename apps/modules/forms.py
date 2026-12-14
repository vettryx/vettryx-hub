"""
==============================================================================
Módulo: Formulários de Módulos (Modules Forms)
Caminho: apps/modules/forms.py
==============================================================================
"""

from common.models import AuxModuleType, AuxPlatform
from django import forms

from modules.models import Module

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"


class ModuleForm(forms.ModelForm):
    class Meta:
        model = Module
        fields = ["name", "platform", "module_type", "slug", "idle", "notes"]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "platform": forms.Select(attrs={"class": INPUT_CLASSES}),
            "module_type": forms.Select(attrs={"class": INPUT_CLASSES}),
            "slug": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "Deixe vazio para gerar automaticamente",
                }
            ),
            "idle": forms.Select(attrs={"class": INPUT_CLASSES}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False
        self.fields["platform"].queryset = AuxPlatform.objects.filter(idle=False).order_by("name")
        self.fields["module_type"].queryset = AuxModuleType.objects.filter(idle=False).order_by(
            "name"
        )
