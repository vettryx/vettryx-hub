# Schema + data migration: adiciona categoria semântica em AuxContactType

import unicodedata

from django.db import migrations, models

EMAIL_KEYWORDS = ("email", "e-mail")
PHONE_INTL_KEYWORDS = ("exterior", "internacional", "intl", "ddi")
PHONE_BR_KEYWORDS = ("tel", "fone", "cel", "whatsapp", "wpp", "movel", "fixo", "phone")


def _infer_category(name: str) -> str:
    normalized = (
        unicodedata.normalize("NFKD", name or "")
        .encode("ASCII", "ignore")
        .decode("utf-8")
        .strip()
        .lower()
    )
    if any(keyword in normalized for keyword in EMAIL_KEYWORDS):
        return "email"
    if any(keyword in normalized for keyword in PHONE_INTL_KEYWORDS):
        return "phone_intl"
    if any(keyword in normalized for keyword in PHONE_BR_KEYWORDS):
        return "phone_br"
    return "other"


def populate_contact_type_categories(apps, schema_editor):
    AuxContactType = apps.get_model("common", "AuxContactType")
    for contact_type in AuxContactType.objects.all().iterator():
        inferred = _infer_category(contact_type.name)
        if contact_type.category != inferred:
            contact_type.category = inferred
            contact_type.save(update_fields=["category"])


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0002_auxplatform"),
    ]

    operations = [
        migrations.AddField(
            model_name="auxcontacttype",
            name="category",
            field=models.CharField(
                choices=[
                    ("email", "E-mail"),
                    ("phone_br", "Telefone (Brasil)"),
                    ("phone_intl", "Telefone Internacional"),
                    ("other", "Outro"),
                ],
                default="other",
                max_length=20,
                verbose_name="Categoria",
            ),
        ),
        migrations.RunPython(populate_contact_type_categories, migrations.RunPython.noop),
    ]
