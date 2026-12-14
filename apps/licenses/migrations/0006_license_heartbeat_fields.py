# Schema migration: adiciona campos de rastreamento e heartbeat em License

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("licenses", "0005_alter_license_api_key"),
    ]

    operations = [
        migrations.AddField(
            model_name="license",
            name="environment",
            field=models.CharField(
                choices=[
                    ("production", "Produção"),
                    ("staging", "Homologação"),
                    ("development", "Desenvolvimento"),
                ],
                default="production",
                max_length=20,
                verbose_name="Ambiente",
            ),
        ),
        migrations.AddField(
            model_name="license",
            name="installed_version",
            field=models.CharField(
                blank=True, max_length=50, verbose_name="Versão Instalada"
            ),
        ),
        migrations.AddField(
            model_name="license",
            name="last_seen_at",
            field=models.DateTimeField(
                blank=True, null=True, verbose_name="Último Sinal (Heartbeat)"
            ),
        ),
        migrations.AddField(
            model_name="license",
            name="platform_version",
            field=models.CharField(
                blank=True, max_length=100, verbose_name="Versão da Plataforma"
            ),
        ),
    ]
