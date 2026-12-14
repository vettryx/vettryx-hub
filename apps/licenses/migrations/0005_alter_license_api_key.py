# Schema migration: torna api_key obrigatório, único e com default=uuid.uuid4

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("licenses", "0004_populate_license_api_key"),
    ]

    operations = [
        migrations.AlterField(
            model_name="license",
            name="api_key",
            field=models.UUIDField(
                db_index=True,
                default=uuid.uuid4,
                editable=False,
                unique=True,
                verbose_name="Chave de API",
            ),
        ),
    ]
