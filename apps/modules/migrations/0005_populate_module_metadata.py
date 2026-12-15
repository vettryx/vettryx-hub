from django.db import migrations


def populate_module_metadata(apps, schema_editor):
    Module = apps.get_model("modules", "Module")
    for mod in Module.objects.select_related("platform").all():
        updated_fields = []
        if not mod.repository_url and mod.slug:
            mod.repository_url = f"https://github.com/vettryx/{mod.slug}"
            updated_fields.append("repository_url")

        if not mod.tech_stack:
            platform_name = (getattr(mod.platform, "name", "") or "").lower()
            if "wordpress" in platform_name or "wp" in platform_name:
                mod.tech_stack = {
                    "language": "PHP 8.2+",
                    "framework": "WordPress 6.4+",
                    "summary": "Plugin WordPress gerenciado pela VETTRYX Tech.",
                }
            else:
                mod.tech_stack = {
                    "language": "Python 3.14",
                    "framework": "Django 6.0+",
                    "summary": "Módulo SaaS / VETTRYX OS gerenciado pela VETTRYX Tech.",
                }
            updated_fields.append("tech_stack")

        if updated_fields:
            mod.save(update_fields=updated_fields)


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):
    dependencies = [
        ("modules", "0004_module_dependencies_health_module_depends_on_and_more"),
    ]

    operations = [
        migrations.RunPython(populate_module_metadata, reverse_code=noop_reverse),
    ]
