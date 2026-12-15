"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/clients/tests.py
==============================================================================

Suíte de testes para geração sequencial de UID, normalização de dados e
contatos do módulo de clientes.
"""

from unittest.mock import MagicMock, patch

import requests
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

    def test_expanded_client_profile_and_get_document_context(self):
        client = Client.objects.create(
            name="RN Pinturas Ltda",
            fantasy_name="RN Pinturas",
            person_type="J",
            cpf_cnpj="12.345.678/0001-99",
            rg_ie="111.222.333.444",
            municipal_registration="987654",
            tax_regime="Simples Nacional",
            email="CONTATO@RNPINTURAS.COM.BR",
            phone="(11) 98888-7777",
            website="https://rnpinturas.com.br",
            cep="01310-100",
            street="Av. Paulista",
            number="1000",
            complement="Sala 42",
            neighborhood="Bela Vista",
            city="São Paulo",
            state="sp",
            legal_rep_name="João Silva",
            legal_rep_cpf="123.456.789-01",
            legal_rep_role="Sócio-Administrador",
            legal_rep_email="JOAO@RNPINTURAS.COM.BR",
            legal_rep_phone="(11) 97777-6666",
        )

        self.assertEqual(client.email, "contato@rnpinturas.com.br")
        self.assertEqual(client.cep, "01310100")
        self.assertEqual(client.state, "SP")
        self.assertEqual(client.legal_rep_cpf, "12345678901")

        ctx = client.get_document_context()
        self.assertEqual(ctx["cpf_cnpj"], "12.345.678/0001-99")
        self.assertEqual(ctx["municipal_registration"], "987654")
        self.assertEqual(ctx["tax_regime"], "Simples Nacional")
        self.assertEqual(ctx["address"]["cep"], "01310-100")
        self.assertIn("Av. Paulista, 1000 (Sala 42)", ctx["address"]["full_line"])
        self.assertIn("São Paulo/SP", ctx["address"]["full_line"])
        self.assertEqual(ctx["legal_representative"]["cpf"], "123.456.789-01")
        self.assertEqual(ctx["legal_representative"]["email"], "joao@rnpinturas.com.br")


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

    def test_cep_lookup_endpoint_returns_normalized_address_and_brasilapi_fallback(self):
        mock_ok = MagicMock()
        mock_ok.status_code = 200
        mock_ok.json.return_value = {
            "logradouro": "Avenida Paulista",
            "bairro": "Bela Vista",
            "localidade": "São Paulo",
            "uf": "SP",
        }
        with patch("clients.views.requests.get", return_value=mock_ok):
            resp = self.client.get(reverse("clients:api_cep_lookup", args=["01310-100"]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(
            resp.json(),
            {
                "cep": "01310-100",
                "street": "Avenida Paulista",
                "neighborhood": "Bela Vista",
                "city": "São Paulo",
                "state": "SP",
            },
        )

        # Fallback automático para BrasilAPI quando ViaCEP falha por rede/indisponibilidade
        mock_brasilapi = MagicMock()
        mock_brasilapi.status_code = 200
        mock_brasilapi.json.return_value = {
            "cep": "30620520",
            "street": "Rua Olaria",
            "neighborhood": "Milionários",
            "city": "Belo Horizonte",
            "state": "MG",
        }
        with patch(
            "clients.views.requests.get",
            side_effect=[requests.Timeout("timeout"), mock_brasilapi],
        ) as mock_get:
            fb_resp = self.client.get(reverse("clients:api_cep_lookup", args=["30620-520"]))
        self.assertEqual(fb_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(mock_get.call_count, 2)
        self.assertIn("brasilapi.com.br", mock_get.call_args_list[1].args[0])
        self.assertEqual(
            fb_resp.json(),
            {
                "cep": "30620-520",
                "street": "Rua Olaria",
                "neighborhood": "Milionários",
                "city": "Belo Horizonte",
                "state": "MG",
            },
        )

        # CEP inválido (< 8 dígitos) -> 400
        bad_resp = self.client.get(reverse("clients:api_cep_lookup", args=["123"]))
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # CEP inexistente no ViaCEP -> 404
        mock_404 = MagicMock()
        mock_404.status_code = 200
        mock_404.json.return_value = {"erro": True}
        with patch("clients.views.requests.get", return_value=mock_404):
            not_found_resp = self.client.get(reverse("clients:api_cep_lookup", args=["99999999"]))
        self.assertEqual(not_found_resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_address_search_endpoint_normalizes_viacep_and_nominatim_and_handles_errors(self):
        search_url = reverse("clients:api_address_search")

        # Query curta (< 3 chars) retorna lista vazia sem chamar serviços externos
        short_resp = self.client.get(search_url, {"q": "av"})
        self.assertEqual(short_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(short_resp.json(), {"results": []})

        # Busca com UF + Cidade combina ViaCEP + Nominatim sem duplicatas
        mock_viacep = MagicMock()
        mock_viacep.status_code = 200
        mock_viacep.json.return_value = [
            {
                "cep": "30130-000",
                "logradouro": "Avenida Afonso Pena",
                "bairro": "Centro",
                "localidade": "Belo Horizonte",
                "uf": "MG",
            }
        ]
        mock_nominatim = MagicMock()
        mock_nominatim.status_code = 200
        mock_nominatim.json.return_value = [
            {
                "display_name": "Avenida Afonso Pena, Funcionários, Belo Horizonte, Minas Gerais",
                "address": {
                    "road": "Avenida Afonso Pena",
                    "suburb": "Funcionários",
                    "city": "Belo Horizonte",
                    "ISO3166-2-lvl4": "BR-MG",
                    "postcode": "30130-007",
                },
            }
        ]
        with patch("clients.views.requests.get", side_effect=[mock_viacep, mock_nominatim]):
            resp = self.client.get(
                search_url,
                {"q": "Afonso Pena", "city": "Belo Horizonte", "state": "mg"},
            )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        results = resp.json()["results"]
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["cep"], "30130-000")
        self.assertEqual(results[0]["street"], "Avenida Afonso Pena")
        self.assertEqual(results[0]["state"], "MG")
        self.assertIn("Belo Horizonte/MG", results[0]["label"])
        self.assertEqual(results[1]["cep"], "30130-007")
        self.assertEqual(results[1]["neighborhood"], "Funcionários")

        # Falha de rede retorna {"results": []} graciosamente sem 500
        with patch("clients.views.requests.get", side_effect=requests.RequestException("down")):
            err_resp = self.client.get(search_url, {"q": "Avenida Paulista"})
        self.assertEqual(err_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(err_resp.json(), {"results": []})

    def test_instant_contact_delete_api_and_modern_form_without_delete_checkbox(self):
        contact_type = AuxContactType.objects.create(name="WhatsApp Comercial")
        contact_own = ClientContact.objects.create(
            client=self.client_obj,
            contact_type=contact_type,
            value="(31) 99999-1234",
        )
        other_client = Client.objects.create(name="Outro Cliente")
        contact_other = ClientContact.objects.create(
            client=other_client,
            contact_type=contact_type,
            value="(11) 98888-4321",
        )

        # Tela de edição não renderiza checkbox DELETE e exibe botão "+ Adicionar Contato"
        edit_resp = self.client.get(reverse("clients:update", args=[self.client_obj.pk]))
        self.assertEqual(edit_resp.status_code, status.HTTP_200_OK)
        self.assertContains(edit_resp, "+ Adicionar Contato")
        self.assertNotContains(edit_resp, "-DELETE")

        # Bloqueia tentativa de remover contato pertencente a outro cliente (404)
        wrong_owner_url = reverse(
            "clients:contact_delete",
            kwargs={"client_pk": self.client_obj.pk, "contact_pk": contact_other.pk},
        )
        wrong_resp = self.client.post(wrong_owner_url)
        self.assertEqual(wrong_resp.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(ClientContact.objects.filter(pk=contact_other.pk).exists())

        # Bloqueia usuário autenticado não-staff (403)
        non_staff = User.objects.create_user(username="portal_only_cli", is_staff=False)
        self.client.force_login(non_staff)
        own_url = reverse(
            "clients:contact_delete",
            kwargs={"client_pk": self.client_obj.pk, "contact_pk": contact_own.pk},
        )
        forbidden_resp = self.client.post(own_url)
        self.assertEqual(forbidden_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(ClientContact.objects.filter(pk=contact_own.pk).exists())

        # Staff remove contato imediatamente (200)
        self.client.force_login(self.user)
        ok_resp = self.client.post(own_url)
        self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_resp.json(), {"status": "ok", "id": contact_own.pk})
        self.assertFalse(ClientContact.objects.filter(pk=contact_own.pk).exists())
