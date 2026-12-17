"""
==============================================================================
Módulo: Formulários de Módulos (Modules Forms)
Caminho: apps/modules/forms.py
==============================================================================
"""

from common.models import AuxModuleType, AuxPlatform
from django import forms
from django.db.models import Q

from modules.models import Module, is_core_module_type

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"


class ModuleForm(forms.ModelForm):
    class Meta:
        model = Module
        fields = [
            "name",
            "platform",
            "module_type",
            "parent_core",
            "declared_version",
            "slug",
            "repository_url",
            "depends_on",
            "idle",
            "notes",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "platform": forms.Select(attrs={"class": INPUT_CLASSES}),
            "module_type": forms.Select(attrs={"class": INPUT_CLASSES}),
            "declared_version": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "parent_core": forms.Select(attrs={"class": INPUT_CLASSES}),
            "slug": forms.TextInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "Deixe vazio para gerar automaticamente",
                }
            ),
            "repository_url": forms.URLInput(
                attrs={
                    "class": INPUT_CLASSES,
                    "placeholder": "https://github.com/vettryx/meu-modulo",
                }
            ),
            "depends_on": forms.SelectMultiple(
                attrs={"class": f"{INPUT_CLASSES} min-h-[120px]"}
            ),
            "idle": forms.Select(attrs={"class": INPUT_CLASSES}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False
        self.fields["parent_core"].required = False
        self.fields["repository_url"].required = False
        self.fields["depends_on"].required = False
        self.fields["parent_core"].empty_label = "Nenhum (somente para módulos Core)"
        self.fields["platform"].queryset = AuxPlatform.objects.filter(idle=False).order_by("name")
        self.fields["module_type"].queryset = AuxModuleType.objects.filter(idle=False).order_by(
            "name"
        )

        core_filter = Q(module_type__name__istartswith="core", idle=False)
        if self.instance and self.instance.parent_core_id:
            core_filter |= Q(pk=self.instance.parent_core_id)

        cores_qs = (
            Module.objects.filter(core_filter)
            .select_related("platform", "module_type")
            .order_by("platform__name", "name")
        )
        if self.instance and self.instance.pk:
            cores_qs = cores_qs.exclude(pk=self.instance.pk)
        self.fields["parent_core"].queryset = cores_qs

        deps_qs = (
            Module.objects.filter(idle=False)
            .select_related("platform", "module_type")
            .order_by("platform__name", "name")
        )
        if self.instance and self.instance.pk:
            deps_qs = deps_qs.exclude(pk=self.instance.pk)
            if self.instance.platform_id and not self.is_bound:
                deps_qs = deps_qs.filter(platform_id=self.instance.platform_id)
        self.fields["depends_on"].queryset = deps_qs

    def _clean_parent_core(self, module_type, platform, parent_core) -> None:
        if not module_type:
            return
        if is_core_module_type(module_type):
            if parent_core is not None:
                self.add_error(
                    "parent_core",
                    "Módulos do tipo Core não podem possuir um Core Pai.",
                )
        elif parent_core is None:
            self.add_error(
                "parent_core",
                "Módulos Addon/Extensão exigem a seleção de um Core Pai.",
            )
        elif not parent_core.is_core:
            self.add_error(
                "parent_core",
                "O módulo selecionado como Core Pai deve ser do tipo Core.",
            )
        elif platform is not None and parent_core.platform_id != platform.pk:
            self.add_error(
                "parent_core",
                "O Core Pai deve pertencer exatamente à mesma plataforma do módulo.",
            )

    def _clean_depends_on(self, platform, depends_on) -> None:
        if not depends_on:
            return
        for dep in depends_on:
            if self.instance and self.instance.pk and dep.pk == self.instance.pk:
                self.add_error("depends_on", "Um módulo não pode depender de si mesmo.")
                return
            if platform is not None and dep.platform_id != platform.pk:
                self.add_error(
                    "depends_on",
                    f"A dependência '{dep.name}' pertence a outra plataforma. "
                    "Selecione apenas módulos da mesma plataforma.",
                )
                return

    def clean(self):
        cleaned_data = super().clean()
        self._clean_parent_core(
            cleaned_data.get("module_type"),
            cleaned_data.get("platform"),
            cleaned_data.get("parent_core"),
        )
        self._clean_depends_on(
            cleaned_data.get("platform"),
            cleaned_data.get("depends_on"),
        )
        return cleaned_data
