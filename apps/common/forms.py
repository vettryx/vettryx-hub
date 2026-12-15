"""
==============================================================================
Módulo: Formulários (Common Forms)
Caminho: apps/common/forms.py
==============================================================================

Formulários web compartilhados, incluindo a personalização do tema White-Label
(`BrandThemeForm`).
"""

import json

from django import forms

from common.color_engine import validate_palette
from common.models import DEFAULT_BRAND_THEME, BrandTheme

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"
FILE_CLASSES = (
    "block w-full text-xs ui-input rounded-xl px-3 py-2 "
    "file:mr-3 file:rounded-lg file:border-0 file:px-3 file:py-1.5 file:text-xs file:font-semibold"
)


class BrandThemeForm(forms.ModelForm):
    """Formulário para edição da paleta dinâmica White-Label e arquivos de marca."""

    palette_json = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={"id": "id_palette_json"}),
    )

    class Meta:
        model = BrandTheme
        fields = [
            "brand_name",
            "default_mode",
            "logo_light",
            "logo_dark",
            "favicon",
            "notes",
        ]
        widgets = {
            "brand_name": forms.TextInput(attrs={"class": INPUT_CLASSES}),
            "default_mode": forms.Select(attrs={"class": INPUT_CLASSES}),
            "logo_light": forms.FileInput(
                attrs={
                    "class": "sr-only",
                    "accept": "image/*",
                    "data-brand-asset-input": "logo_light",
                }
            ),
            "logo_dark": forms.FileInput(
                attrs={
                    "class": "sr-only",
                    "accept": "image/*",
                    "data-brand-asset-input": "logo_dark",
                }
            ),
            "favicon": forms.FileInput(
                attrs={
                    "class": "sr-only",
                    "accept": "image/*,.ico",
                    "data-brand-asset-input": "favicon",
                }
            ),
            "notes": forms.Textarea(attrs={"class": INPUT_CLASSES, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            palette = (
                self.instance.get_effective_palette()
                if self.instance
                else BrandTheme.get_active().get_effective_palette()
            )
            self.fields["palette_json"].initial = json.dumps(palette, ensure_ascii=False)

    def _extract_legacy_palette_from_post(self) -> list[dict[str, str]] | None:
        """Mantém compatibilidade com POST legado enviando os 5 campos HEX individuais."""
        legacy_specs = (
            ("Primária", "primary", "primary_color"),
            ("Destaque", "accent", "accent_color"),
            ("Secundária", "secondary", "secondary_color"),
            ("Superfície", "surface", "surface_color"),
            ("Neutra", "muted", "muted_color"),
        )
        if not any(field in self.data for _, _, field in legacy_specs):
            return None

        return [
            {
                "name": label,
                "role": role,
                "hex": (self.data.get(field) or DEFAULT_BRAND_THEME[field]).strip(),
            }
            for label, role, field in legacy_specs
        ]

    def clean(self):
        cleaned_data = super().clean()
        raw_palette = self.data.get("palette_json")

        if raw_palette is not None and raw_palette.strip() != "":
            try:
                parsed = json.loads(raw_palette)
            except json.JSONDecodeError:
                self.add_error("palette_json", "JSON da paleta de cores inválido.")
                return cleaned_data
            try:
                resolved = validate_palette(parsed)
            except ValueError as exc:
                self.add_error("palette_json", str(exc))
                return cleaned_data
        else:
            legacy_palette = self._extract_legacy_palette_from_post()
            if legacy_palette is None:
                self.add_error(
                    "palette_json",
                    "A paleta deve conter entre 1 e 20 cores válidas.",
                )
                return cleaned_data
            try:
                resolved = validate_palette(legacy_palette)
            except ValueError as exc:
                self.add_error("palette_json", str(exc))
                return cleaned_data

        cleaned_data["resolved_palette"] = resolved
        self.instance.palette = resolved
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.palette = self.cleaned_data["resolved_palette"]
        if commit:
            instance.save()
        return instance
