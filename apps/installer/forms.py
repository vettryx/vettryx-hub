"""
==============================================================================
Módulo: Formulários do Instalador (Installer Forms)
Caminho: apps/installer/forms.py
==============================================================================
"""

from common.models import DEFAULT_BRAND_THEME, HEX_COLOR_VALIDATOR, BrandTheme
from django import forms
from django.contrib.auth.password_validation import validate_password

from vettryx_hub.instance_config import DEFAULT_DB_PORTS

INPUT_CLASSES = "w-full rounded-xl px-3.5 py-2.5 text-sm ui-input"


class DatabaseSetupForm(forms.Form):
    """Passo 2 — Configuração do motor de banco de dados."""

    ENGINE_CHOICES = [
        ("sqlite", "SQLite (Arquivo local — ideal para início rápido)"),
        ("postgresql", "PostgreSQL (Recomendado para produção)"),
        ("mysql", "MySQL / MariaDB"),
    ]

    engine = forms.ChoiceField(
        label="Motor de Banco de Dados",
        choices=ENGINE_CHOICES,
        initial="sqlite",
        widget=forms.Select(attrs={"class": INPUT_CLASSES, "x-model": "engine", "@change": "onEngineChange()"}),
    )
    name = forms.CharField(
        label="Caminho do Arquivo / Nome do Banco",
        max_length=255,
        initial="db.sqlite3",
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "x-model": "name"}),
    )
    user = forms.CharField(
        label="Usuário",
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "x-model": "user"}),
    )
    password = forms.CharField(
        label="Senha",
        max_length=255,
        required=False,
        widget=forms.PasswordInput(
            render_value=True,
            attrs={"class": INPUT_CLASSES, "x-model": "password"},
        ),
    )
    host = forms.CharField(
        label="Host",
        max_length=255,
        required=False,
        initial="127.0.0.1",
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "x-model": "host"}),
    )
    port = forms.CharField(
        label="Porta",
        max_length=10,
        required=False,
        initial="5432",
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "x-model": "port"}),
    )

    def clean(self):
        cleaned = super().clean()
        engine = (cleaned.get("engine") or "sqlite").strip().lower()
        name = (cleaned.get("name") or "").strip()

        if not name:
            self.add_error("name", "Informe o nome do banco ou caminho do arquivo SQLite.")

        if engine in ("postgresql", "mysql"):
            if not (cleaned.get("user") or "").strip():
                self.add_error("user", "Informe o usuário do banco de dados.")
            if not (cleaned.get("host") or "").strip():
                self.add_error("host", "Informe o host do banco de dados.")
            if not (cleaned.get("port") or "").strip():
                cleaned["port"] = DEFAULT_DB_PORTS[engine]
        else:
            cleaned["user"] = ""
            cleaned["password"] = ""
            cleaned["host"] = ""
            cleaned["port"] = ""

        return cleaned


class BrandingSetupForm(forms.Form):
    """Passo 3 — Identidade visual, hosts permitidos e Design Tokens iniciais."""

    brand_name = forms.CharField(
        label="Nome da Marca",
        max_length=120,
        initial=DEFAULT_BRAND_THEME["brand_name"],
        widget=forms.TextInput(attrs={"class": INPUT_CLASSES, "x-model": "brandName"}),
    )
    allowed_hosts = forms.CharField(
        label="Domínios / Hosts Permitidos (separados por vírgula)",
        max_length=500,
        initial="127.0.0.1,localhost",
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASSES, "placeholder": "hub.suaempresa.com.br,127.0.0.1,localhost"}
        ),
    )
    default_mode = forms.ChoiceField(
        label="Modo Padrão",
        choices=BrandTheme.ThemeMode.choices,
        initial=DEFAULT_BRAND_THEME["default_mode"],
        widget=forms.Select(attrs={"class": INPUT_CLASSES}),
    )
    primary_color = forms.CharField(
        label="Cor Primária",
        max_length=7,
        initial=DEFAULT_BRAND_THEME["primary_color"],
        validators=[HEX_COLOR_VALIDATOR],
    )
    accent_color = forms.CharField(
        label="Cor de Destaque (Accent)",
        max_length=7,
        initial=DEFAULT_BRAND_THEME["accent_color"],
        validators=[HEX_COLOR_VALIDATOR],
    )
    secondary_color = forms.CharField(
        label="Cor Secundária",
        max_length=7,
        initial=DEFAULT_BRAND_THEME["secondary_color"],
        validators=[HEX_COLOR_VALIDATOR],
    )
    surface_color = forms.CharField(
        label="Cor de Superfície",
        max_length=7,
        initial=DEFAULT_BRAND_THEME["surface_color"],
        validators=[HEX_COLOR_VALIDATOR],
    )
    muted_color = forms.CharField(
        label="Cor Neutra (Muted)",
        max_length=7,
        initial=DEFAULT_BRAND_THEME["muted_color"],
        validators=[HEX_COLOR_VALIDATOR],
    )

    def clean_allowed_hosts(self):
        raw = self.cleaned_data["allowed_hosts"]
        hosts = [h.strip() for h in raw.split(",") if h.strip()]
        if not hosts:
            raise forms.ValidationError("Informe pelo menos um host ou domínio válido.")
        return hosts


class AdminAccountSetupForm(forms.Form):
    """Passo 4 — Criação da conta administradora inicial."""

    username = forms.CharField(
        label="Usuário Administrador",
        min_length=3,
        max_length=150,
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASSES, "autocomplete": "username", "placeholder": "admin"}
        ),
    )
    email = forms.EmailField(
        label="E-mail do Administrador",
        widget=forms.EmailInput(
            attrs={"class": INPUT_CLASSES, "autocomplete": "email", "placeholder": "admin@empresa.com.br"}
        ),
    )
    password = forms.CharField(
        label="Senha",
        widget=forms.PasswordInput(
            attrs={"class": INPUT_CLASSES, "autocomplete": "new-password", "placeholder": "Mínimo 8 caracteres"}
        ),
    )
    password_confirm = forms.CharField(
        label="Confirmar Senha",
        widget=forms.PasswordInput(
            attrs={"class": INPUT_CLASSES, "autocomplete": "new-password", "placeholder": "Repita a senha"}
        ),
    )

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        password_confirm = cleaned.get("password_confirm")

        if password and password_confirm and password != password_confirm:
            self.add_error("password_confirm", "As senhas informadas não conferem.")
            return cleaned

        if password:
            try:
                validate_password(password)
            except forms.ValidationError as exc:
                self.add_error("password", exc)

        return cleaned
