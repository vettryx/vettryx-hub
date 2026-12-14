# Schema migration: adiciona tabela brand_themes para motor White-Label

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0003_auxcontacttype_category"),
    ]

    operations = [
        migrations.CreateModel(
            name="BrandTheme",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "notes",
                    models.TextField(blank=True, null=True, verbose_name="Observações"),
                ),
                (
                    "brand_name",
                    models.CharField(
                        default="VETTRYX Hub",
                        max_length=120,
                        verbose_name="Nome da Marca",
                    ),
                ),
                (
                    "primary_color",
                    models.CharField(
                        default="#023047",
                        max_length=7,
                        validators=[
                            django.core.validators.RegexValidator(
                                message="Informe uma cor hexadecimal válida no formato #RRGGBB (ex.: #023047).",
                                regex="^#[0-9A-Fa-f]{6}$",
                            )
                        ],
                        verbose_name="Cor Primária",
                    ),
                ),
                (
                    "accent_color",
                    models.CharField(
                        default="#39E74F",
                        max_length=7,
                        validators=[
                            django.core.validators.RegexValidator(
                                message="Informe uma cor hexadecimal válida no formato #RRGGBB (ex.: #023047).",
                                regex="^#[0-9A-Fa-f]{6}$",
                            )
                        ],
                        verbose_name="Cor de Destaque (Accent)",
                    ),
                ),
                (
                    "secondary_color",
                    models.CharField(
                        default="#00C2FF",
                        max_length=7,
                        validators=[
                            django.core.validators.RegexValidator(
                                message="Informe uma cor hexadecimal válida no formato #RRGGBB (ex.: #023047).",
                                regex="^#[0-9A-Fa-f]{6}$",
                            )
                        ],
                        verbose_name="Cor Secundária",
                    ),
                ),
                (
                    "surface_color",
                    models.CharField(
                        default="#F0F8FF",
                        max_length=7,
                        validators=[
                            django.core.validators.RegexValidator(
                                message="Informe uma cor hexadecimal válida no formato #RRGGBB (ex.: #023047).",
                                regex="^#[0-9A-Fa-f]{6}$",
                            )
                        ],
                        verbose_name="Cor de Superfície",
                    ),
                ),
                (
                    "muted_color",
                    models.CharField(
                        default="#64748B",
                        max_length=7,
                        validators=[
                            django.core.validators.RegexValidator(
                                message="Informe uma cor hexadecimal válida no formato #RRGGBB (ex.: #023047).",
                                regex="^#[0-9A-Fa-f]{6}$",
                            )
                        ],
                        verbose_name="Cor Neutra (Muted)",
                    ),
                ),
                (
                    "default_mode",
                    models.CharField(
                        choices=[("dark", "Escuro"), ("light", "Claro")],
                        default="dark",
                        max_length=10,
                        verbose_name="Modo Padrão",
                    ),
                ),
                (
                    "logo_light",
                    models.ImageField(
                        blank=True,
                        null=True,
                        upload_to="branding/",
                        verbose_name="Logo (Fundos Claros)",
                    ),
                ),
                (
                    "logo_dark",
                    models.ImageField(
                        blank=True,
                        null=True,
                        upload_to="branding/",
                        verbose_name="Logo (Fundos Escuros)",
                    ),
                ),
                (
                    "favicon",
                    models.ImageField(
                        blank=True,
                        null=True,
                        upload_to="branding/",
                        verbose_name="Favicon",
                    ),
                ),
                (
                    "is_active",
                    models.BooleanField(default=True, verbose_name="Tema Ativo?"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="Atualizado em"),
                ),
            ],
            options={
                "verbose_name": "Tema da Marca",
                "verbose_name_plural": "Temas da Marca",
                "db_table": "brand_themes",
                "ordering": ["-is_active", "-updated_at"],
            },
        ),
    ]
