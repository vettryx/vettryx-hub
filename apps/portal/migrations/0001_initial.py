# Initial schema migration for Portal do Cliente (ClientUser)

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("clients", "0003_alter_client_uid"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ClientUser",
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
                    "role",
                    models.CharField(
                        choices=[("owner", "Proprietário"), ("member", "Membro")],
                        default="owner",
                        max_length=20,
                        verbose_name="Papel no Portal",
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
                    "client",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="portal_users",
                        to="clients.client",
                        verbose_name="Cliente",
                    ),
                ),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="client_portal_profile",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Usuário",
                    ),
                ),
            ],
            options={
                "verbose_name": "Usuário do Portal",
                "verbose_name_plural": "Usuários do Portal",
                "db_table": "client_portal_users",
                "ordering": ["client__name", "user__username"],
            },
        ),
    ]
