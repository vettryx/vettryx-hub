"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/clients/tests.py
==============================================================================

Suíte de testes para geração sequencial de UID, normalização de dados e
contatos do módulo de clientes.
"""

from common.models import AuxContactType
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from rest_framework import status

from clients.models import Client, ClientContact

User = get_user_model()


class ClientModelTests(TestCase):
    """Cobre regras de negócio e integridade de Client e ClientContact."""

    def test_sequential_uid_generation_and_formatting(self):
        first = Client.objects.create(name="Primeiro Cliente")
        second = Client.objects.create(name="Segundo Cliente")
        third = Client.objects.create(name="Terceiro Cliente")

        self.assertEqual(first.uid, 1)
        self.assertEqual(second.uid, 2)
        self.assertEqual(third.uid, 3)
        self.assertEqual(first.uid_formatted, "000.001")
        self.assertEqual(third.uid_formatted, "000.003")

        # Re-salvar cliente existente preserva o UID original
        first.fantasy_name = "Fantasia Atualizada"
        first.save()
        first.refresh_from_db()
        self.assertEqual(first.uid, 1)

    def test_name_and_document_normalization(self):
        client = Client.objects.create(
            name="  Soluções Técnicas Águia Ltda.  ",
            fantasy_name="  Águia Comércio & Serviço  ",
            cpf_cnpj="12.345.678/0001-99",
            rg_ie="123.456.789-x",
        )

        self.assertEqual(client.name, "SOLUCOES TECNICAS AGUIA LTDA.")
        self.assertEqual(client.fantasy_name, "AGUIA COMERCIO & SERVICO")
        self.assertEqual(client.cpf_cnpj, "12345678000199")
        self.assertEqual(client.rg_ie, "123456789X")

    def test_partial_unique_constraint_on_cpf_cnpj(self):
        Client.objects.create(name="Sem Documento A", cpf_cnpj=None)
        Client.objects.create(name="Sem Documento B", cpf_cnpj=None)
        Client.objects.create(name="Com Documento", cpf_cnpj="11.222.333/0001-81")

        with self.assertRaises(IntegrityError):
            Client.objects.create(name="Duplicado", cpf_cnpj="11222333000181")

    def test_client_contact_normalization_without_fixed_ids(self):
        client = Client.objects.create(name="Cliente Contato")
        contact_type = AuxContactType.objects.create(id=999, name="Celular Corporativo")
        contact = ClientContact.objects.create(
            client=client,
            contact_type=contact_type,
            value="(21) 99999-1111",
        )
        self.assertEqual(contact.value, "+5521999991111")


class ClientWebViewsTests(TestCase):
    """Cobre listagem, detalhe e inativação lógica de clientes pela UI web."""

    def setUp(self):
        self.user = User.objects.create_user(username="cli_user", is_staff=True)
        self.client.force_login(self.user)
        self.client_obj = Client.objects.create(name="Empresa Web")

    def test_list_and_detail_render_200(self):
        list_resp = self.client.get(reverse("clients:list"))
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertContains(list_resp, "EMPRESA WEB")

        detail_resp = self.client.get(reverse("clients:detail", args=[self.client_obj.pk]))
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertContains(detail_resp, self.client_obj.uid_formatted)

    def test_toggle_idle_inactivates_client(self):
        resp = self.client.post(
            reverse("clients:toggle_idle", args=[self.client_obj.pk]),
            follow=True,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.client_obj.refresh_from_db()
        self.assertTrue(self.client_obj.idle)
