"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/common/tests.py
==============================================================================

Suíte de testes para autenticação M2M (BearerLicenseAuthentication) e
normalização semântica de contatos (AuxContactType / ContactBase).
"""

import uuid
from datetime import timedelta

from clients.models import Client, ClientContact
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from licenses.models import License
from rest_framework import status
from rest_framework.test import APITestCase

from common.models import AuxContactType


class BearerLicenseAuthenticationTests(APITestCase):
    """Cobre os cenários de autenticação M2M por api_key."""

    def setUp(self):
        self.sync_url = reverse("licenses:api_sync")
        self.client_obj = Client.objects.create(name="Empresa Teste")
        self.license = License.objects.create(
            client=self.client_obj,
            site_url="https://cliente-teste.com.br",
        )

    def test_valid_api_key_authenticates_successfully(self):
        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["license"]["status"], "active")

    def test_missing_authorization_header_returns_401(self):
        response = self.client.get(self.sync_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_malformed_authorization_header_returns_401(self):
        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION="Bearer",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        response_extra = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key} extra",
        )
        self.assertEqual(response_extra.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_malformed_uuid_token_returns_401_without_server_error(self):
        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION="Bearer token-invalido-nao-uuid",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_nonexistent_token_returns_401(self):
        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {uuid.uuid4()}",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_idle_license_returns_401(self):
        self.license.idle = True
        self.license.save(update_fields=["idle"])

        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_expired_license_returns_401(self):
        self.license.expiration_date = timezone.now() - timedelta(minutes=1)
        self.license.save(update_fields=["expiration_date"])

        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_future_expiration_license_authenticates_successfully(self):
        self.license.expiration_date = timezone.now() + timedelta(days=30)
        self.license.save(update_fields=["expiration_date"])

        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_idle_client_blocks_license_with_401(self):
        self.client_obj.idle = True
        self.client_obj.save(update_fields=["idle"])

        response = self.client.get(
            self.sync_url,
            HTTP_AUTHORIZATION=f"Bearer {self.license.api_key}",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class ContactBaseNormalizationTests(TestCase):
    """Garante normalização semântica em ContactBase sem depender de IDs fixos."""

    def setUp(self):
        self.client_obj = Client.objects.create(name="Cliente Contatos")

    def test_contact_normalization_independent_of_primary_key_ids(self):
        # Cria tipos com IDs arbitrários fora da faixa hardcoded antiga (1..7)
        email_type = AuxContactType.objects.create(id=501, name="E-mail Corporativo")
        br_phone_type = AuxContactType.objects.create(id=502, name="WhatsApp Comercial")
        intl_phone_type = AuxContactType.objects.create(id=503, name="Telefone Exterior")
        other_type = AuxContactType.objects.create(id=504, name="Website")

        self.assertEqual(email_type.category, AuxContactType.ContactCategory.EMAIL)
        self.assertEqual(br_phone_type.category, AuxContactType.ContactCategory.PHONE_BR)
        self.assertEqual(intl_phone_type.category, AuxContactType.ContactCategory.PHONE_INTL)
        self.assertEqual(other_type.category, AuxContactType.ContactCategory.OTHER)

        email_contact = ClientContact.objects.create(
            client=self.client_obj,
            contact_type=email_type,
            value="  Contato@VETTRYX.com.br  ",
        )
        br_contact = ClientContact.objects.create(
            client=self.client_obj,
            contact_type=br_phone_type,
            value=" (11) 98765-4321 ",
        )
        br_with_ddi = ClientContact.objects.create(
            client=self.client_obj,
            contact_type=br_phone_type,
            value="+55 (11) 98765-4321",
        )
        intl_contact = ClientContact.objects.create(
            client=self.client_obj,
            contact_type=intl_phone_type,
            value="+1 (555) 123-4567",
        )
        other_contact = ClientContact.objects.create(
            client=self.client_obj,
            contact_type=other_type,
            value="  https://vettryx.com.br  ",
        )

        self.assertEqual(email_contact.value, "contato@vettryx.com.br")
        self.assertEqual(br_contact.value, "+5511987654321")
        self.assertEqual(br_with_ddi.value, "+5511987654321")
        self.assertEqual(intl_contact.value, "+15551234567")
        self.assertEqual(other_contact.value, "https://vettryx.com.br")

    def test_explicit_category_overrides_generic_type_name(self):
        custom_email = AuxContactType.objects.create(
            id=601,
            name="Canal Financeiro",
            category=AuxContactType.ContactCategory.EMAIL,
        )
        contact = ClientContact.objects.create(
            client=self.client_obj,
            contact_type=custom_email,
            value="Financeiro@Empresa.COM",
        )
        self.assertEqual(contact.value, "financeiro@empresa.com")
