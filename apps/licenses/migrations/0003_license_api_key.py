# Generated manually for safe schema + data migration of License.api_key

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("licenses", "0002_licensemodulepermission"),
    ]

    operations = [
        migrations.AddField(
            model_name="license",
            name="api_key",
            field=models.UUIDField(
                db_index=True,
                editable=False,
                null=True,
                verbose_name="Chave de API",
            ),
        ),
    ]
