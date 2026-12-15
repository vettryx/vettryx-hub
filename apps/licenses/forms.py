"""
==============================================================================
Módulo: Formulários de Licenças (Licenses Forms)
Caminho: apps/licenses/forms.py
==============================================================================
"""

from clients.models import Client
from django import forms
from django.db.models import Q
from modules.models import Module

from licenses.models import License, LicenseModulePermission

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
    addons = forms.ModelMultipleChoiceField(
        queryset=Module.objects.none(),
        required=False,
        label="Addons Habilitados",
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = License
        fields = [
            "client",
            "core_module",
            "site_url",
            "environment",
            "expiration_date",
            "idle",
            "notes",
        ]
        widgets = {
            "client": forms.Select(attrs={"class": INPUT_CLASSES}),
            "core_module": forms.Select(attrs={"class": INPUT_CLASSES}),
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

        core_filter = Q(module_type__name__istartswith="core", idle=False)
        if self.instance and self.instance.core_module_id:
            core_filter |= Q(pk=self.instance.core_module_id)
        self.fields["core_module"].queryset = (
            Module.objects.filter(core_filter)
            .select_related("platform", "module_type")
            .order_by("platform__name", "name")
        )
        self.fields["core_module"].empty_label = "Selecione o Core / Sistema Base"

        self.fields["addons"].queryset = (
            Module.objects.filter(idle=False, parent_core__isnull=False)
            .select_related("platform", "module_type", "parent_core")
            .order_by("parent_core__name", "name")
        )

        if self.instance and self.instance.pk and not self.is_bound:
            self.fields["addons"].initial = list(
                self.instance.permissions.filter(
                    is_enabled=True,
                    idle=False,
                    module__parent_core__isnull=False,
                ).values_list("module_id", flat=True)
            )

    def clean(self):
        cleaned_data = super().clean()
        core_module = cleaned_data.get("core_module")
        addons = cleaned_data.get("addons")

        if core_module is not None and not core_module.is_core:
            self.add_error(
                "core_module",
                "O Core / Sistema Base da licença deve ser um módulo do tipo Core.",
            )

        if addons:
            if core_module is None:
                self.add_error(
                    "addons",
                    "Selecione primeiro um Core / Sistema Base para habilitar addons.",
                )
            else:
                invalid_addons = [
                    mod.name
                    for mod in addons
                    if mod.parent_core_id != core_module.pk
                    or mod.platform_id != core_module.platform_id
                ]
                if invalid_addons:
                    joined = ", ".join(invalid_addons)
                    self.add_error(
                        "addons",
                        f"Addons incompatíveis com o Core '{core_module.name}': {joined}.",
                    )

        return cleaned_data

    def save(self, commit=True):
        license_obj = super().save(commit=commit)
        if not commit:
            return license_obj

        core_module = self.cleaned_data.get("core_module")
        selected_addons = list(self.cleaned_data.get("addons") or [])

        if core_module is not None:
            # Garante o Core Base habilitado na licença
            LicenseModulePermission.objects.update_or_create(
                license=license_obj,
                module=core_module,
                defaults={"is_enabled": True, "idle": False},
            )
            selected_ids = {mod.pk for mod in selected_addons}
            for addon in selected_addons:
                LicenseModulePermission.objects.update_or_create(
                    license=license_obj,
                    module=addon,
                    defaults={"is_enabled": True, "idle": False},
                )
            # Desabilita addons filhos deste Core que foram desmarcados
            LicenseModulePermission.objects.filter(
                license=license_obj,
                module__parent_core=core_module,
                is_enabled=True,
            ).exclude(module_id__in=selected_ids).update(is_enabled=False)

        return license_obj
