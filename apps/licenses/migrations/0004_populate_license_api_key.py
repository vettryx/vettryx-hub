# Data migration: preenche api_key = uuid para todas as licenças existentes

from django.db import migrations


def populate_api_key_from_uuid(apps, schema_editor):
    License = apps.get_model("licenses", "License")
    for license_obj in License.objects.filter(api_key__isnull=True).iterator():
        license_obj.api_key = license_obj.uuid
        license_obj.save(update_fields=["api_key"])


class Migration(migrations.Migration):

    dependencies = [
        ("licenses", "0003_license_api_key"),
    ]

    operations = [
        migrations.RunPython(populate_api_key_from_uuid, migrations.RunPython.noop),
    ]
