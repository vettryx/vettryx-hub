# Initial schema migration for Central de Releases (Release + ReleaseDownloadLog)

import django.core.validators
import django.db.models.deletion
import releases.models
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("licenses", "0005_alter_license_api_key"),
        ("modules", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Release",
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
                    "idle",
                    models.BooleanField(
                        choices=[(False, "Não"), (True, "Sim")],
                        default=False,
                        verbose_name="Inativo?",
                    ),
                ),
                (
                    "version",
                    models.CharField(
                        max_length=50,
                        validators=[
                            django.core.validators.RegexValidator(
                                message="Informe uma versão SemVer válida (ex.: 1.0.0 ou 1.2.3-rc.1).",
                                regex="^(\\d+)\\.(\\d+)\\.(\\d+)(?:-([0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*))?$",
                            )
                        ],
                        verbose_name="Versão (SemVer)",
                    ),
                ),
                (
                    "channel",
                    models.CharField(
                        choices=[
                            ("stable", "Estável"),
                            ("rc", "Release Candidate (RC)"),
                            ("beta", "Beta"),
                        ],
                        default="stable",
                        max_length=20,
                        verbose_name="Canal",
                    ),
                ),
                ("changelog", models.TextField(blank=True, verbose_name="Changelog")),
                (
                    "package_file",
                    models.FileField(
                        upload_to="releases/%Y/%m/",
                        validators=[releases.models.validate_package_extension],
                        verbose_name="Pacote",
                    ),
                ),
                (
                    "sha256",
                    models.CharField(
                        blank=True,
                        editable=False,
                        max_length=64,
                        verbose_name="Checksum SHA-256",
                    ),
                ),
                (
                    "file_size",
                    models.PositiveBigIntegerField(
                        default=0, editable=False, verbose_name="Tamanho (bytes)"
                    ),
                ),
                (
                    "min_platform_version",
                    models.CharField(
                        blank=True,
                        max_length=50,
                        verbose_name="Versão Mínima da Plataforma",
                    ),
                ),
                (
                    "is_published",
                    models.BooleanField(default=False, verbose_name="Publicado?"),
                ),
                (
                    "is_mandatory",
                    models.BooleanField(
                        default=False, verbose_name="Atualização Obrigatória?"
                    ),
                ),
                (
                    "published_at",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="Publicado em"
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="Criado em"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="Atualizado em"),
                ),
                (
                    "module",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="releases",
                        to="modules.module",
                        verbose_name="Módulo",
                    ),
                ),
            ],
            options={
                "verbose_name": "Release",
                "verbose_name_plural": "Releases",
                "db_table": "releases",
                "ordering": ["-created_at"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("module", "version"),
                        name="unique_module_release_version",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="ReleaseDownloadLog",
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
                    "ip_address",
                    models.GenericIPAddressField(
                        blank=True, null=True, verbose_name="Endereço IP"
                    ),
                ),
                (
                    "user_agent",
                    models.CharField(
                        blank=True, max_length=255, verbose_name="User-Agent"
                    ),
                ),
                (
                    "downloaded_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="Baixado em"),
                ),
                (
                    "license",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="release_downloads",
                        to="licenses.license",
                        verbose_name="Licença",
                    ),
                ),
                (
                    "release",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="download_logs",
                        to="releases.release",
                        verbose_name="Release",
                    ),
                ),
            ],
            options={
                "verbose_name": "Log de Download de Release",
                "verbose_name_plural": "Logs de Downloads de Releases",
                "db_table": "release_download_logs",
                "ordering": ["-downloaded_at"],
            },
        ),
    ]
