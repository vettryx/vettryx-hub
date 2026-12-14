"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/common/tests.py
==============================================================================

Suíte de testes para autenticação M2M (BearerLicenseAuthentication) e
normalização semântica de contatos (AuxContactType / ContactBase).
"""

import re
import uuid
from datetime import timedelta

from clients.models import Client, ClientContact
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from licenses.models import License
from rest_framework import status
from rest_framework.test import APITestCase

from common.models import DEFAULT_BRAND_THEME, AuxContactType, BrandTheme

User = get_user_model()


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


class BrandThemeModelTests(TestCase):
    """Cobre fallback padrão VETTRYX, validação HEX e reset de BrandTheme."""

    def test_default_fallback_returns_vettryx_palette_when_db_empty(self):
        self.assertEqual(BrandTheme.objects.count(), 0)
        theme = BrandTheme.get_active()
        self.assertEqual(theme.brand_name, DEFAULT_BRAND_THEME["brand_name"])
        self.assertEqual(theme.primary_color, "#023047")
        self.assertEqual(theme.accent_color, "#39E74F")
        self.assertEqual(theme.secondary_color, "#00C2FF")
        self.assertEqual(theme.surface_color, "#F0F8FF")
        self.assertEqual(theme.muted_color, "#64748B")
        self.assertEqual(theme.default_mode, "dark")

    def test_invalid_hex_color_raises_validation_error(self):
        for invalid_color in ("red", "#123", "023047", "#GGGGGG"):
            theme = BrandTheme(primary_color=invalid_color)
            with self.assertRaises(ValidationError):
                theme.full_clean()

    def test_activating_new_theme_deactivates_previous_and_normalizes_hex(self):
        first = BrandTheme.objects.create(brand_name="Marca A", primary_color="#112233")
        second = BrandTheme.objects.create(brand_name="Marca B", primary_color="#aabbcc")

        first.refresh_from_db()
        self.assertFalse(first.is_active)
        self.assertTrue(second.is_active)
        self.assertEqual(second.primary_color, "#AABBCC")
        self.assertEqual(BrandTheme.get_active().pk, second.pk)


class WebUIAuthThemeAndOrderingTests(TestCase):
    """Cobre proteção de login, Dashboard, White-Label e whitelist de order_by."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="operador",
            is_staff=True,
        )
        self.client_a = Client.objects.create(name="Alpha Sistemas")
        self.client_b = Client.objects.create(name="Zeta Solucoes")

    def test_web_routes_redirect_anonymous_users_to_login(self):
        protected_urls = [
            reverse("common:dashboard"),
            reverse("common:theme_settings"),
            reverse("clients:list"),
            reverse("modules:list"),
            reverse("licenses_web:list"),
            reverse("telemetry_web:list"),
        ]
        login_url = reverse("two_factor:login")

        for url in protected_urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, status.HTTP_302_FOUND)
            self.assertTrue(response["Location"].startswith(login_url))

    def test_dashboard_renders_with_kpis_and_brand_tokens(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("common:dashboard"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, reverse("common:theme_css"))
        self.assertEqual(response.context["kpis"]["active_clients"], 2)

    def test_theme_settings_updates_and_resets_brand_theme(self):
        self.client.force_login(self.user)
        theme_url = reverse("common:theme_settings")
        theme_css_url = reverse("common:theme_css")

        get_resp = self.client.get(theme_url)
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)

        post_resp = self.client.post(
            theme_url,
            data={
                "brand_name": "RN Pinturas Hub",
                "primary_color": "#102030",
                "accent_color": "#00FFAA",
                "secondary_color": "#2288FF",
                "surface_color": "#F8FAFC",
                "muted_color": "#475569",
                "default_mode": "light",
                "notes": "Tema customizado",
            },
            follow=True,
        )
        self.assertEqual(post_resp.status_code, status.HTTP_200_OK)
        self.assertContains(post_resp, "RN Pinturas Hub")

        css_after_update = self.client.get(theme_css_url)
        self.assertContains(css_after_update, "--brand-primary: #102030;")
        self.assertContains(css_after_update, "--brand-accent: #00FFAA;")

        reset_resp = self.client.post(reverse("common:theme_reset"), follow=True)
        self.assertEqual(reset_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(BrandTheme.get_active().brand_name, "VETTRYX Hub")

        css_after_reset = self.client.get(theme_css_url)
        self.assertContains(css_after_reset, "--brand-primary: #023047;")

    def test_common_list_view_blocks_disallowed_order_by_and_supports_htmx(self):
        self.client.force_login(self.user)
        clients_url = reverse("clients:list")

        # Campo não permitido na whitelist (notes / relação sensível) cai no default_ordering ("name")
        blocked_resp = self.client.get(clients_url, {"order_by": "-licenses__api_key"})
        self.assertEqual(blocked_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(blocked_resp.context["current_ordering"], "name")
        names_default = [c.name for c in blocked_resp.context["object_list"]]
        self.assertEqual(names_default, ["ALPHA SISTEMAS", "ZETA SOLUCOES"])

        # Campo permitido na whitelist funciona com prefixo '-'
        allowed_resp = self.client.get(clients_url, {"order_by": "-name"})
        self.assertEqual(allowed_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(allowed_resp.context["current_ordering"], "-name")
        names_desc = [c.name for c in allowed_resp.context["object_list"]]
        self.assertEqual(names_desc, ["ZETA SOLUCOES", "ALPHA SISTEMAS"])

        # Requisição HTMX retorna apenas o template parcial (sem <html>)
        htmx_resp = self.client.get(clients_url, HTTP_HX_REQUEST="true")
        self.assertEqual(htmx_resp.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(htmx_resp, "clients/partials/table.html")
        self.assertNotContains(htmx_resp, "<html")


class ThemeCSSAndTemplateAuditTests(TestCase):
    """Garante /theme.css público e ausência total de CSS/JS inline nos templates."""

    def test_theme_css_returns_200_without_login_and_serves_active_tokens(self):
        url = reverse("common:theme_css")

        # Fallback padrão VETTRYX sem autenticação
        resp_default = self.client.get(url)
        self.assertEqual(resp_default.status_code, status.HTTP_200_OK)
        self.assertIn("text/css", resp_default["Content-Type"])
        self.assertEqual(resp_default["Cache-Control"], "no-cache")
        self.assertContains(resp_default, "--brand-primary: #023047;")
        self.assertContains(resp_default, "--brand-accent: #39E74F;")

        # Tema customizado ativo refletido imediatamente no CSS
        BrandTheme.objects.create(
            brand_name="Cliente Custom",
            primary_color="#123456",
            accent_color="#ABCDEF",
        )
        resp_custom = self.client.get(url)
        self.assertEqual(resp_custom.status_code, status.HTTP_200_OK)
        self.assertContains(resp_custom, "--brand-primary: #123456;")
        self.assertContains(resp_custom, "--brand-accent: #ABCDEF;")

    def test_templates_have_no_inline_style_or_script_blocks(self):
        templates_dir = settings.BASE_DIR / "templates"
        html_files = sorted(templates_dir.rglob("*.html"))
        self.assertGreater(len(html_files), 0)

        style_tag_re = re.compile(r"<style\b", re.IGNORECASE)
        script_tag_re = re.compile(r"<script\b([^>]*)>", re.IGNORECASE)
        inline_handler_re = re.compile(r"\bon(?:click|change|submit)\s*=", re.IGNORECASE)

        for template_path in html_files:
            rel_path = template_path.relative_to(templates_dir).as_posix()
            content = template_path.read_text(encoding="utf-8")

            self.assertIsNone(
                style_tag_re.search(content),
                f"Tag <style> inline proibida encontrada em templates/{rel_path}",
            )
            self.assertIsNone(
                inline_handler_re.search(content),
                f"Handler JS inline proibido encontrado em templates/{rel_path}",
            )

            for match in script_tag_re.finditer(content):
                attrs = match.group(1)
                self.assertEqual(
                    rel_path,
                    "js_includes.html",
                    f"Tag <script> só é permitida em templates/js_includes.html (encontrada em {rel_path})",
                )
                self.assertIn(
                    "src=",
                    attrs.lower(),
                    f"Tag <script> inline sem src encontrada em templates/{rel_path}",
                )
