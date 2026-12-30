"""
==============================================================================
Módulo: Testes Automatizados (Tests)
Caminho: apps/common/tests.py
==============================================================================

Suíte de testes para autenticação M2M (BearerLicenseAuthentication) e
normalização semântica de contatos (AuxContactType / ContactBase).
"""

import io
import json
import re
import tempfile
import tomllib
import uuid
from datetime import timedelta

from clients.models import Client, ClientContact
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import Client as Browser
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from licenses.models import License, LicenseModulePermission
from modules.models import Module
from PIL import Image
from releases.models import Release, ReleaseDownloadLog, parse_semver
from rest_framework import status
from rest_framework.test import APITestCase
from telemetry.models import TelemetryLog
from vettryx_ui_core.models import BrandTheme as UIBrandTheme

from common.changelog_data import (
    ALLOWED_NOTE_CATEGORIES,
    PLATFORM_RELEASES,
    clear_changelog_cache,
    get_current_version,
    get_platform_releases,
    parse_changelog_markdown,
)
from common.color_engine import (
    DEFAULT_VETTRYX_PALETTE,
    build_theme_tokens,
    generate_office_variations,
    normalize_hex,
)
from common.models import (
    DEFAULT_BRAND_THEME,
    AuxContactType,
    AuxModuleType,
    AuxPlatform,
    BrandTheme,
    DashboardPreference,
    UserChangelogState,
)
from common.templatetags.formatting_filters import (
    format_cep,
    format_document,
    format_phone,
)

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
        self.assertContains(response, 'class="vx-kpi-grid"', count=1)
        grid = response.content.decode().split('class="vx-kpi-grid">', 1)[1].split("</div>", 1)[0]
        self.assertEqual(grid.count('<a href="'), 7)
        for component in ("vx-kpi", "vx-kpi-title", "vx-kpi-value"):
            self.assertContains(response, f'class="{component}"', count=7)
        actions = response.content.decode().split('aria-label="Ações rápidas">', 1)[1].split("</nav>", 1)[0]
        self.assertEqual(actions.count('class="vx-btn vx-btn--secondary"'), 5)
        self.assertNotIn("vx-btn--ghost", actions)

    def test_theme_settings_updates_and_resets_brand_theme(self):
        self.client.force_login(self.user)
        theme_url = reverse("vettryx_ui:theme_settings")
        theme_css_url = reverse("vettryx_ui:theme_css")

        get_resp = self.client.get(theme_url)
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertTemplateUsed(get_resp, "base.html")
        self.assertContains(get_resp, "Segurança (2FA)")
        self.assertContains(get_resp, "Novidades")

        post_resp = self.client.post(
            theme_url,
            data={
                "name": "RN Pinturas Hub",
                "tagline": "Tema customizado",
                "default_mode": "light",
                "palette_json": json.dumps(
                    ["#102030", "#00FFAA", "#2288FF", "#F8FAFC", "#475569"]
                ),
            },
            follow=True,
        )
        self.assertEqual(post_resp.status_code, status.HTTP_200_OK)
        self.assertContains(post_resp, "RN Pinturas Hub")

        css_after_update = self.client.get(theme_css_url)
        self.assertContains(css_after_update, "--brand-primary: #102030;")
        self.assertContains(css_after_update, "--brand-accent: #00FFAA;")

        reset_resp = self.client.post(reverse("vettryx_ui:theme_reset"), follow=True)
        self.assertEqual(reset_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(UIBrandTheme.get_active().get_palette()[0], "#023047")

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

    def test_ui_core_detail_layouts(self):
        templates = settings.BASE_DIR / "templates"
        cases = (
            (
                "modules/partials/table.html",
                'class="vx-datatable-toolbar">',
                '<div> <button type="button" data-expand',
            ),
            (
                "modules/detail.html",
                'class="vx-kpi-value">{{ outdated_count }}',
                "vx-kpi-value{% if outdated_count",
            ),
            (
                "licenses/detail.html",
                'class="vx-bi-grid"> {% for item in module_rows',
                'vtx-grid-2"> {% for item in module_rows',
            ),
            (
                "releases/detail.html",
                'vtx-actions-row"> <code class="vx-meta-item">{{ object.sha256',
                '<code class="vtx-actions-row">',
            ),
            (
                "telemetry/list.html",
                'ui-md-quote"> <code class="ui-md-code" x-text="selectedLog.message"',
                '<p class="vtx-card vtx-card-body" x-text="selectedLog.message"',
            ),
        )
        for path, expected, regression in cases:
            with self.subTest(template=path):
                markup = " ".join((templates / path).read_text(encoding="utf-8").split())
                self.assertIn(expected, markup)
                self.assertNotIn(regression, markup)

    def test_public_pwa_configuration(self):
        manifest = self.client.get(reverse("vettryx_ui:pwa_manifest")).json()
        self.assertEqual(manifest["short_name"], "VETTRYX Hub")
        for key in ("id", "scope", "start_url"):
            self.assertEqual(manifest[key], "/")
        worker = self.client.get(reverse("vettryx_ui:pwa_service_worker"))
        self.assertContains(worker, "vettryx-hub")
        self.assertEqual(self.client.get(reverse("vettryx_ui:pwa_offline")).status_code, 200)

    @override_settings(VETTRYX_UI_PWA_OFFLINE_ENABLED=False)
    def test_offline_routes_disabled(self):
        for route in ("pwa_service_worker", "pwa_offline"):
            self.assertEqual(self.client.get(reverse(f"vettryx_ui:{route}")).status_code, 404)

    def test_theme_css_returns_200_without_login_and_serves_active_tokens(self):
        url = reverse("vettryx_ui:theme_css")

        # Fallback padrão VETTRYX sem autenticação
        resp_default = self.client.get(url)
        self.assertEqual(resp_default.status_code, status.HTTP_200_OK)
        self.assertIn("text/css", resp_default["Content-Type"])
        self.assertIn("must-revalidate", resp_default["Cache-Control"])
        self.assertTrue(resp_default.has_header("ETag"))
        self.assertContains(resp_default, "--brand-primary: #023047;")
        self.assertContains(resp_default, "--brand-accent: #39E74F;")

        # Tema customizado ativo refletido imediatamente no CSS
        UIBrandTheme.objects.create(
            name="Cliente Custom",
            palette=["#123456", "#ABCDEF", "#00C2FF", "#F0F8FF", "#64748B"],
        )
        resp_custom = self.client.get(url)
        self.assertEqual(resp_custom.status_code, status.HTTP_200_OK)
        self.assertContains(resp_custom, "--brand-primary: #123456;")
        self.assertContains(resp_custom, "--brand-accent: #ABCDEF;")

    def test_core_ajax_lists(self):
        user = User.objects.create(username="list-admin", is_staff=True, is_superuser=True)
        self.client.force_login(user)
        for namespace in ("clients", "modules", "licenses_web", "releases_web", "telemetry_web", "users"):
            with self.subTest(namespace=namespace):
                url = reverse(f"{namespace}:list")
                page = self.client.get(url)
                self.assertContains(page, "data-datatable-ajax", count=1)
                self.assertContains(page, "filter_alt_off")
                self.assertContains(page, 'for="id_filter_q"')
                self.assertNotContains(page, "hx-trigger=")
                result = self.client.get(url, {"q": "no-match-xyz"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
                self.assertContains(result, "data-datatable-results", count=1)
                self.assertNotContains(result, "list-admin</p>")
                self.assertNotContains(result, "hx-get=")

    def test_hub_uses_core_styles_only(self):
        self.assertEqual(settings.VETTRYX_UI_BASE_TEMPLATE, "base.html")
        styles = settings.BASE_DIR / "static" / "css"
        self.assertEqual(list(styles.rglob("*.css")), [])
        actions = (settings.BASE_DIR / "static/js/hub-ui.js").read_text(encoding="utf-8")
        for template in (settings.BASE_DIR / "templates").rglob("*.html"):
            with self.subTest(template=template.name):
                source = template.read_text(encoding="utf-8")
                for binding in re.findall(r'x-bind="(hub\w+)"', source):
                    self.assertIn(f'Alpine.bind("{binding}"', actions)
                self.assertNotRegex(source, r"list-layout\.css|hub\.css|tailwind|ui-(?:btn|card|badge|input)\b|\s@[\w.-]+=")

    def test_templates_have_no_inline_style_or_script_blocks(self):
        templates_dir = settings.BASE_DIR / "templates"
        html_files = sorted(templates_dir.rglob("*.html"))
        self.assertGreater(len(html_files), 0)

        style_tag_re = re.compile(r"<style\b", re.IGNORECASE)
        inline_style_attr_re = re.compile(r"(?:^|[\s<])style\s*=", re.IGNORECASE)
        script_tag_re = re.compile(r"<script\b([^>]*)>", re.IGNORECASE)
        inline_handler_re = re.compile(r"\son[a-z]+\s*=", re.IGNORECASE)

        for template_path in html_files:
            rel_path = template_path.relative_to(templates_dir).as_posix()
            content = template_path.read_text(encoding="utf-8")

            self.assertIsNone(
                style_tag_re.search(content),
                f"Tag <style> inline proibida encontrada em templates/{rel_path}",
            )
            self.assertIsNone(
                inline_style_attr_re.search(content),
                f"Atributo style=\"...\" inline proibido encontrado em templates/{rel_path}",
            )
            self.assertIsNone(
                inline_handler_re.search(content),
                f"Handler JS inline proibido encontrado em templates/{rel_path}",
            )

            self.assertIsNone(script_tag_re.search(content), f"Tag script em {rel_path}")


class DynamicColorEngineAndPaletteTests(TestCase):
    """Cobre o motor matemático estilo Office, BrandTheme.palette, /theme.css e /api/v1/theme/."""

    def setUp(self):
        self.staff_user = User.objects.create_user(username="palette_admin", is_staff=True)

    def test_generate_office_variations_handles_standard_white_and_black(self):
        # 1. Cor cromática média (#00C2FF): 3 tons claros (+80/+60/+40) e 2 escuros (-25/-50)
        chromatic = generate_office_variations("#00c2ff")
        self.assertEqual(len(chromatic), 5)
        self.assertEqual([v["level"] for v in chromatic], [100, 200, 300, 500, 700])
        self.assertEqual([v["label"] for v in chromatic], ["+80%", "+60%", "+40%", "-25%", "-50%"])
        self.assertEqual(len({v["hex"] for v in chromatic}), 5)

        # 2. Branco puro (#FFFFFF): 5 tons progressivamente mais escuros (não vira tudo branco)
        white_vars = generate_office_variations("#FFFFFF")
        self.assertEqual(len(white_vars), 5)
        self.assertEqual([v["label"] for v in white_vars], ["-5%", "-15%", "-25%", "-35%", "-50%"])
        self.assertNotIn("#FFFFFF", [v["hex"] for v in white_vars])
        self.assertEqual(len({v["hex"] for v in white_vars}), 5)

        # 3. Preto puro (#000000): 5 tons progressivamente mais claros (não vira tudo preto)
        black_vars = generate_office_variations("#000000")
        self.assertEqual(len(black_vars), 5)
        self.assertEqual([v["label"] for v in black_vars], ["+50%", "+35%", "+25%", "+15%", "+5%"])
        self.assertNotIn("#000000", [v["hex"] for v in black_vars])
        self.assertEqual(len({v["hex"] for v in black_vars}), 5)

        # Validação de normalize_hex
        self.assertEqual(normalize_hex("  #0a1b2c "), "#0A1B2C")
        with self.assertRaises(ValueError):
            normalize_hex("azul")

    def test_build_theme_tokens_with_minimal_default_and_extended_palettes(self):
        # Paleta mínima de 1 cor -> deriva accent e secondary automaticamente + fallbacks surface/muted
        tokens_1 = build_theme_tokens([{"name": "Azul", "role": "primary", "hex": "#1D4ED8"}])
        self.assertEqual(len(tokens_1["palette"]), 1)
        self.assertEqual(tokens_1["semantic_tokens"]["primary"], "#1D4ED8")
        self.assertEqual(tokens_1["semantic_tokens"]["surface"], "#F0F8FF")
        self.assertEqual(tokens_1["semantic_tokens"]["muted"], "#64748B")
        self.assertNotEqual(tokens_1["semantic_tokens"]["secondary"], "#1D4ED8")
        self.assertIn("--brand-color-1", tokens_1["css_variables"])
        self.assertIn("--brand-color-1-700", tokens_1["css_variables"])

        # Paleta de 2 cores -> usa 1ª e 2ª + deriva secondary + mantém surface/muted padrão
        tokens_2 = build_theme_tokens(
            [
                {"name": "Base", "role": "primary", "hex": "#111827"},
                {"name": "Ação", "role": "accent", "hex": "#F59E0B"},
            ]
        )
        self.assertEqual(tokens_2["semantic_tokens"]["primary"], "#111827")
        self.assertEqual(tokens_2["semantic_tokens"]["accent"], "#F59E0B")
        self.assertEqual(tokens_2["semantic_tokens"]["surface"], "#F0F8FF")
        self.assertEqual(tokens_2["semantic_tokens"]["muted"], "#64748B")

        # Paleta padrão (5 cores)
        tokens_5 = build_theme_tokens(DEFAULT_VETTRYX_PALETTE)
        self.assertEqual(len(tokens_5["palette"]), 5)
        self.assertEqual(tokens_5["semantic_tokens"]["primary"], "#023047")
        self.assertEqual(tokens_5["semantic_tokens"]["accent"], "#39E74F")

        # Paleta estendida (8 cores)
        extended = [
            {"name": f"Cor {idx}", "role": "custom", "hex": f"#{idx}0{idx}5{idx}A"}
            for idx in range(1, 9)
        ]
        tokens_8 = build_theme_tokens(extended)
        self.assertEqual(len(tokens_8["palette"]), 8)
        self.assertIn("--brand-color-8", tokens_8["css_variables"])
        self.assertIn("--brand-color-8-500", tokens_8["css_variables"])

    def test_theme_settings_post_saves_3_and_7_color_palettes_and_rejects_invalid(self):
        self.client.force_login(self.staff_user)
        url = reverse("vettryx_ui:theme_settings")

        # 1. Paleta customizada com 3 cores
        palette_3 = ["#1E3A8A", "#10B981", "#06B6D4"]
        resp_3 = self.client.post(
            url,
            data={
                "name": "Empresa Tres Cores",
                "tagline": "",
                "default_mode": "light",
                "palette_json": json.dumps(palette_3),
            },
            follow=True,
        )
        self.assertEqual(resp_3.status_code, status.HTTP_200_OK)
        active = UIBrandTheme.get_active()
        self.assertEqual(len(active.get_palette()), 3)
        self.assertEqual(active.get_tokens()["semantic"]["primary"], "#1E3A8A")
        self.assertEqual(active.get_tokens()["semantic"]["surface"], "#F0F8FF")

        # 2. Paleta estendida com 7 cores
        palette_7 = [
            "#0F172A",
            "#22C55E",
            "#0EA5E9",
            "#F8FAFC",
            "#64748B",
            "#F97316",
            "#8B5CF6",
        ]
        resp_7 = self.client.post(
            url,
            data={
                "name": "Empresa Sete Cores",
                "tagline": "",
                "default_mode": "dark",
                "palette_json": json.dumps(palette_7),
            },
            follow=True,
        )
        self.assertEqual(resp_7.status_code, status.HTTP_200_OK)
        active = UIBrandTheme.get_active()
        self.assertEqual(len(active.get_palette()), 7)
        self.assertEqual(active.get_palette()[6], "#8B5CF6")

        # 3. Rejeita HEX inválido
        resp_bad_hex = self.client.post(
            url,
            data={
                "name": "Invalido",
                "tagline": "",
                "default_mode": "dark",
                "palette_json": json.dumps(["#ZZZZZZ"]),
            },
        )
        self.assertEqual(resp_bad_hex.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("palette_json", resp_bad_hex.context["form"].errors)

        # 4. Rejeita lista vazia
        resp_empty = self.client.post(
            url,
            data={
                "name": "Vazio",
                "tagline": "",
                "default_mode": "dark",
                "palette_json": "[]",
            },
        )
        self.assertEqual(resp_empty.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("palette_json", resp_empty.context["form"].errors)
        # Mantém a paleta válida anterior intacta
        self.assertEqual(len(UIBrandTheme.get_active().get_palette()), 7)

    def test_theme_css_and_api_endpoint_expose_dynamic_palette_and_variations(self):
        UIBrandTheme.objects.create(
            name="VETTRYX OS Client",
            default_mode="dark",
            palette=["#0B2545", "#10B981", "#D97706"],
        )

        # GET /theme.css
        css_resp = self.client.get(reverse("vettryx_ui:theme_css"))
        self.assertEqual(css_resp.status_code, status.HTTP_200_OK)
        self.assertContains(css_resp, "--brand-primary: #0B2545;")
        self.assertContains(css_resp, "--brand-color-1: #0B2545;")
        self.assertContains(css_resp, "--brand-color-3: #D97706;")
        self.assertContains(css_resp, ".bg-brand-c3")
        self.assertContains(css_resp, ".bg-brand-c3-v5")

        # GET /api/v1/theme/
        api_resp = self.client.get(reverse("vettryx_ui:theme_api"))
        self.assertEqual(api_resp.status_code, status.HTTP_200_OK)
        payload = api_resp.json()
        self.assertEqual(payload["name"], "VETTRYX OS Client")
        self.assertEqual(payload["default_mode"], "dark")
        self.assertEqual(len(payload["palette"]), 3)
        self.assertEqual(len(payload["matrix"][2]["variations"]), 5)
        self.assertEqual(payload["semantic"]["primary"], "#0B2545")
        self.assertEqual(payload["semantic"]["accent"], "#10B981")
        self.assertEqual(payload["semantic"]["surface"], "#F0F8FF")


class PlatformChangelogAndWhatsNewTests(TestCase):
    """Cobre consistência do histórico SemVer, pop-up automático, /changelog/ack/ e /changelog/."""

    def setUp(self):
        self.staff_user = User.objects.create_user(username="changelog_staff", is_staff=True)

    def test_compact_release_uses_first_note_as_summary(self):
        releases = parse_changelog_markdown(
            "## [1.4.3] - 2026-12-21\n\n- Atualiza UI Core.\n- Segunda nota."
        )
        (release,) = releases
        self.assertEqual(release["title"], "Atualização de dependências")
        self.assertEqual(release["summary"], "Atualiza UI Core.")
        self.assertEqual(release["notes"][0], {"category": "Melhoria", "text": release["summary"]})
        self.assertEqual(len(release["notes"]), 2)

    def test_compact_release_requires_date(self):
        self.assertEqual(parse_changelog_markdown("## [1.4.3]\n- Sem data."), [])

    def test_platform_releases_are_valid_descending_semver_and_synced_with_pyproject(self):
        self.assertGreaterEqual(len(PLATFORM_RELEASES), 10)

        pyproject_data = tomllib.loads(
            (settings.BASE_DIR / "pyproject.toml").read_text(encoding="utf-8")
        )
        pyproject_version = pyproject_data["project"]["version"]
        self.assertEqual(get_current_version(), pyproject_version)

        parsed_versions = []
        seen_versions = set()
        for rel in PLATFORM_RELEASES:
            version = rel["version"]
            self.assertNotIn(version, seen_versions)
            seen_versions.add(version)
            parsed_versions.append(parse_semver(version))
            self.assertIn(rel["channel"], ("pre-release", "stable"))
            self.assertTrue(rel["title"].strip())
            self.assertTrue(rel["summary"].strip())
            self.assertGreater(len(rel["notes"]), 0)
            for note in rel["notes"]:
                self.assertIn(note["category"], ALLOWED_NOTE_CATEGORIES)
                self.assertTrue(note["text"].strip())

        # Deve estar ordenado estritamente da versão mais recente para a mais antiga
        self.assertEqual(parsed_versions, sorted(parsed_versions, reverse=True))

    def test_whats_new_modal_layout_and_duplicate_summary(self):
        note = "Texto da primeira nota"
        html = render_to_string(
            "includes/whats_new_modal.html",
            {
                "user": self.staff_user,
                "latest_platform_release": {
                    "version": "1.2.3",
                    "title": "Atualização",
                    "summary": note,
                    "notes": [{"category": "Correção", "text": note}],
                },
            },
        )
        self.assertIn('id="vx-release-notes-modal"', html)
        self.assertIn('class="vtx-modal-dialog vx-release-dialog"', html)
        header, body = html.split("</header>")
        self.assertIn('<header class="vtx-modal-header">', header)
        self.assertIn('form="vx-release-ack"', header)
        self.assertIn('<section class="vtx-modal-body">', body)
        self.assertEqual(html.count(note), 1)
        self.assertLess(body.index("O que mudou nesta versão"), body.index(note))
        footer = body.split("</section>")[1].split("</form>")[0]
        self.assertIn('class="vtx-modal-footer"', footer)
        self.assertIn("Histórico completo", footer)
        self.assertIn("Entendi", footer)

    def test_whats_new_modal_auto_opens_and_ack_persists_read_state(self):
        # Usuário anônimo na tela de login não vê o modal
        anon_resp = self.client.get(reverse("two_factor:login"))
        self.assertEqual(anon_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(anon_resp.context["show_whats_new_modal"])

        # Usuário autenticado sem UserChangelogState recebe show_whats_new_modal=True
        self.client.force_login(self.staff_user)
        dash_first = self.client.get(reverse("common:dashboard"))
        self.assertEqual(dash_first.status_code, status.HTTP_200_OK)
        self.assertTrue(dash_first.context["has_unseen_release"])
        self.assertTrue(dash_first.context["show_whats_new_modal"])
        self.assertTemplateUsed(dash_first, "vettryx_ui/components/changelog.html")
        self.assertContains(dash_first, "data-release-unread")
        self.assertContains(dash_first, 'aria-label="Fechar novidades">\N{MULTIPLICATION SIGN}</button>')
        self.assertContains(dash_first, f"v{get_current_version()}")

        # POST /changelog/ack/ persiste versão lida e desativa o modal no próximo carregamento
        ack_resp = self.client.post(reverse("common:changelog_ack"))
        self.assertEqual(ack_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(
            ack_resp.json(),
            {"status": "ok", "version": get_current_version()},
        )
        state = UserChangelogState.objects.get(user=self.staff_user)
        self.assertEqual(state.last_seen_version, get_current_version())

        dash_second = self.client.get(reverse("common:dashboard"))
        self.assertEqual(dash_second.status_code, status.HTTP_200_OK)
        self.assertFalse(dash_second.context["has_unseen_release"])
        self.assertFalse(dash_second.context["show_whats_new_modal"])
        self.assertNotContains(dash_second, "data-release-unread")

    def test_changelog_page_renders_full_history_and_marks_current_version_as_seen(self):
        # Protegida por login
        anon_resp = self.client.get(reverse("common:changelog"))
        self.assertEqual(anon_resp.status_code, status.HTTP_302_FOUND)

        self.client.force_login(self.staff_user)
        self.assertFalse(UserChangelogState.objects.filter(user=self.staff_user).exists())

        resp = self.client.get(reverse("common:changelog"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertFalse(resp.context["show_whats_new_modal"])
        self.assertContains(resp, "Novidades")
        self.assertContains(resp, "Atual")
        self.assertContains(resp, 'data-modal-open="vx-release-notes-modal"')
        self.assertContains(resp, 'vx-changelog-current" aria-current="true"', count=1)
        self.assertContains(resp, f"v{get_current_version()}")
        self.assertContains(resp, "v0.1.0")
        self.assertContains(resp, 'class="vtx-card vtx-card-body vx-changelog-current"', count=1)
        history = resp.content.decode()
        current = history.split("vx-changelog-current", 1)[1].split("</article>", 1)[0]
        self.assertIn(f"v{get_current_version()}", current)
        self.assertIn('<article class="vtx-card vtx-card-body">', history)
        self.assertNotIn('<li class="vtx-actions-row">', current)
        self.assertRegex(current, r'<li>\s*<span\s+class="vx-badge [^"]+"\s*>[^<]+</span>\s*<span>')

        # Abrir /changelog/ marca automaticamente a versão atual como lida
        state = UserChangelogState.objects.get(user=self.staff_user)
        self.assertEqual(state.last_seen_version, get_current_version())

    def test_changelog_markdown_parser_channels_and_cache_invalidation(self):
        sample_md = """# Changelog — Teste

## [1.0.0] - 2027-01-10 — Lançamento Oficial
> Primeira versão estável de produção.

### Novidade
- Contratos v1 congelados.

## [0.16.0] - 2026-12-15 — Pré-lançamento
> Melhorias finais antes da v1.

### Correção
- Corrige autocomplete de endereço.
"""
        parsed = parse_changelog_markdown(sample_md)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["version"], "1.0.0")
        self.assertEqual(parsed[0]["channel"], "stable")
        self.assertEqual(parsed[0]["notes"][0]["category"], "Novidade")
        self.assertEqual(parsed[1]["version"], "0.16.0")
        self.assertEqual(parsed[1]["channel"], "pre-release")
        self.assertEqual(parsed[1]["notes"][0]["category"], "Correção")

        clear_changelog_cache()
        reloaded = get_platform_releases()
        self.assertEqual(reloaded[0]["version"], get_current_version())

    def test_brand_theme_asset_delete_api_removes_file_and_enforces_permissions(self):
        img_buffer = io.BytesIO()
        Image.new("RGB", (64, 64), color=(2, 48, 71)).save(img_buffer, format="PNG")
        logo_file = SimpleUploadedFile(
            "logo_dark_test.png",
            img_buffer.getvalue(),
            content_type="image/png",
        )

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                theme = UIBrandTheme.objects.create(
                    name="Marca Assets",
                    logo_dark=logo_file,
                )
                self.assertTrue(bool(theme.logo_dark))

                # Tela /settings/theme/ não usa ClearableFileInput (-clear) e traz botão Remover
                self.client.force_login(self.staff_user)
                page_resp = self.client.get(reverse("vettryx_ui:theme_settings"))
                self.assertEqual(page_resp.status_code, status.HTTP_200_OK)
                self.assertContains(page_resp, 'data-remove-brand-asset="logo_dark"')
                self.assertNotContains(page_resp, "logo_dark-clear")

                # Campo inválido -> 400
                bad_resp = self.client.post(
                    reverse("vettryx_ui:theme_asset_delete", args=["brand_name"])
                )
                self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

                # Usuário não-staff -> 403 (não remove a imagem)
                non_staff = User.objects.create_user(username="theme_non_staff", is_staff=False)
                self.client.force_login(non_staff)
                forbidden_resp = self.client.post(
                    reverse("vettryx_ui:theme_asset_delete", args=["logo_dark"])
                )
                self.assertEqual(forbidden_resp.status_code, status.HTTP_403_FORBIDDEN)
                theme.refresh_from_db()
                self.assertTrue(bool(theme.logo_dark))

                # Staff remove imediatamente -> 200
                self.client.force_login(self.staff_user)
                ok_resp = self.client.post(
                    reverse("vettryx_ui:theme_asset_delete", args=["logo_dark"])
                )
                self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
                self.assertTrue(ok_resp.json()["ok"])
                self.assertEqual(ok_resp.json()["field"], "logo_dark")
                theme.refresh_from_db()
                self.assertFalse(bool(theme.logo_dark))


class FormattingTemplateFiltersTests(TestCase):
    """Cobre os filtros format_document, format_phone e format_cep."""

    def test_formatting_filters_cover_cpf_cnpj_phones_and_cep(self):
        self.assertEqual(format_document("12345678901"), "123.456.789-01")
        self.assertEqual(format_document("53545328000150"), "53.545.328/0001-50")
        self.assertEqual(format_document(""), "")

        self.assertEqual(format_cep("30620520"), "30620-520")
        self.assertEqual(format_cep("30620-520"), "30620-520")
        self.assertEqual(format_cep(""), "")

        self.assertEqual(format_phone("3133334444"), "(31) 3333-4444")
        self.assertEqual(format_phone("31991904415"), "(31) 99190-4415")
        self.assertEqual(format_phone("+5531991904415"), "(31) 99190-4415")
        self.assertEqual(format_phone("+553133334444"), "(31) 3333-4444")
        self.assertEqual(format_phone("+15551234567"), "+1 555 123-4567")
        self.assertEqual(format_phone("+351912345678"), "+35 19 12345-678")
        self.assertEqual(format_phone(""), "")


class DashboardMetricsAPIViewTests(TestCase):
    """Cobre séries, detalhamento e preferências do painel BI."""

    def setUp(self):
        self.staff_user = User.objects.create_user(username="dash_metrics_staff", is_staff=True)
        self.non_staff = User.objects.create_user(username="dash_metrics_user", is_staff=False)
        self.platform_wp = AuxPlatform.objects.create(name="WordPress")
        self.core_type = AuxModuleType.objects.create(name="Core")
        self.addon_type = AuxModuleType.objects.create(name="Addon")
        self.wp_core = Module.objects.create(
            name="VETTRYX WP Core",
            platform=self.platform_wp,
            module_type=self.core_type,
            slug="vettryx-wp-core-dash",
        )
        self.wp_addon = Module.objects.create(
            name="WP SEO Dash",
            platform=self.platform_wp,
            module_type=self.addon_type,
            parent_core=self.wp_core,
            slug="wp-seo-dash",
        )
        self.client_obj = Client.objects.create(name="Cliente Metricas")

    def test_dashboard_metrics_endpoint_returns_all_chart_datasets_and_enforces_staff(self):
        url = reverse("common:api_dashboard_metrics")

        # Não-staff recebe 403
        self.client.force_login(self.non_staff)
        forbidden = self.client.get(url)
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                rel = Release.objects.create(
                    module=self.wp_core,
                    version="2.0.0",
                    is_published=True,
                    package_file=SimpleUploadedFile("core-2.0.0.zip", b"zip"),
                )
                lic_ok = License.objects.create(
                    client=self.client_obj,
                    core_module=self.wp_core,
                    site_url="https://atualizado.vettryx.com.br",
                    installed_version="2.0.0",
                    last_seen_at=timezone.now(),
                )
                lic_old = License.objects.create(
                    client=self.client_obj,
                    core_module=self.wp_core,
                    site_url="https://antigo.vettryx.com.br",
                    installed_version="1.5.0",
                    last_seen_at=timezone.now(),
                )
                License.objects.create(
                    client=self.client_obj,
                    core_module=self.wp_core,
                    site_url="https://sem-sinal.vettryx.com.br",
                )
                LicenseModulePermission.objects.create(
                    license=lic_ok, module=self.wp_core, is_enabled=True
                )
                LicenseModulePermission.objects.create(
                    license=lic_old, module=self.wp_core, is_enabled=True
                )
                ReleaseDownloadLog.objects.create(release=rel, license=lic_ok)

                TelemetryLog.objects.create(license=lic_ok, level="ERR", message="Teste")
                TelemetryLog.objects.create(license=lic_ok, level="INFO", message="Ignorar")
                self.client.force_login(self.staff_user)
                resp = self.client.get(url, {"days": 7})

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        totals = {
            "module_adoption": 2,
            "modules_by_platform": 2,
            "fleet_version_health": 3,
            "release_downloads": 1,
            "heartbeats_activity": 2,
            "telemetry_errors": 1,
        }
        self.assertEqual(data.keys(), totals.keys())
        self.assertEqual(data["module_adoption"]["labels"], [self.wp_core.name])
        self.assertEqual(data["modules_by_platform"]["labels"], ["WordPress"])
        self.assertCountEqual(
            data["fleet_version_health"]["labels"],
            ["Atualizada", "Desatualizada", "Sem sinal no período"],
        )
        detail = reverse("common:api_dashboard_drilldown")
        for metric, total in totals.items():
            params = {"metric": metric, "days": 7}
            series = self.client.get(url, params).json()
            self.assertEqual(series, data[metric])
            self.assertEqual(sum(series["values"]), total)
            self.assertEqual(len(self.client.get(detail, params).json()["rows"]), total)
            for label, count in zip(series["labels"], series["values"], strict=True):
                result = self.client.get(detail, {**params, "label": label}).json()
                self.assertEqual(len(result["rows"]), count)
                for row in result["rows"]:
                    self.assertEqual(row[result["columns"][0]["key"]], label)
                    self.assertEqual(set(row), {column["key"] for column in result["columns"]})

    def test_period_and_invalid_queries(self):
        self.client.force_login(self.staff_user)
        url = reverse("common:api_dashboard_metrics")
        License.objects.create(
            client=self.client_obj,
            core_module=self.wp_core,
            site_url="https://teste.example.org",
            last_seen_at=timezone.now() - timedelta(days=10),
        )
        for days, expected in ((7, 0), (30, 1), (90, 1), (365, 1)):
            series = self.client.get(url, {"metric": "heartbeats_activity", "days": days}).json()
            self.assertEqual(len(series["labels"]), days)
            self.assertEqual(sum(series["values"]), expected)
        self.assertFalse(
            any(self.client.get(url, {"metric": "release_downloads"}).json()["values"])
        )
        for params in ({"metric": "invalid"}, {"days": "8"}, {"days": "abc"}):
            self.assertEqual(self.client.get(url, params).status_code, 400)
        self.assertEqual(
            self.client.get(reverse("common:api_dashboard_drilldown")).status_code, 400
        )

    def test_board_preferences_csrf_and_isolation(self):
        browser = Browser(enforce_csrf_checks=True)
        browser.force_login(self.staff_user)
        home = reverse("common:dashboard")
        save = reverse("common:api_dashboard_preferences")
        reset = reverse("common:api_dashboard_preferences_reset")
        page = browser.get(home)
        self.assertContains(page, 'data-bi-board="dashboard"')
        self.assertContains(page, "data-bi-export")
        self.assertContains(page, "bi-dashboard.js", count=1)
        self.assertContains(page, "chart.umd.min.js", count=1)
        self.assertContains(page, "hub-ui.js", count=1)
        original = page.context["widgets"]
        widgets = [{k: v for k, v in item.items() if k != "title"} for item in reversed(original)]
        widgets[0].update(enabled=False, width="full", days=90, type="pie")
        payload = {"board_id": "dashboard", "widgets": widgets}
        for endpoint in (save, reset):
            self.assertEqual(
                browser.post(endpoint, payload, content_type="application/json").status_code, 403
            )
        headers = {
            "HTTP_X_CSRFTOKEN": browser.cookies["csrftoken"].value,
            "content_type": "application/json",
        }
        self.assertEqual(browser.post(save, payload, **headers).status_code, 200)
        current = browser.get(home).context["widgets"]
        self.assertEqual(current[0], {**widgets[0], "title": original[-1]["title"]})
        other = User.objects.create_user(username="other_staff", is_staff=True)
        self.client.force_login(other)
        self.assertEqual(self.client.get(home).context["widgets"], original)
        for bad in (
            {"days": 8},
            {"enabled": 1},
            {"id": widgets[1]["id"]},
            {"width": "large"},
            {"type": "html"},
        ):
            invalid = [{**widgets[0], **bad}, *widgets[1:]]
            self.assertEqual(
                browser.post(save, {**payload, "widgets": invalid}, **headers).status_code, 400
            )
        self.assertEqual(browser.post(save, "{", **headers).status_code, 400)
        self.assertEqual(browser.post(reset, {"board_id": "other"}, **headers).status_code, 400)
        self.assertEqual(
            DashboardPreference.objects.get(user=self.staff_user).config["widgets"], widgets
        )
        self.assertEqual(browser.post(reset, {"board_id": "dashboard"}, **headers).status_code, 200)
        self.assertEqual(browser.get(home).context["widgets"], original)

    def test_board_restricts_access(self):
        self.client.force_login(self.non_staff)
        self.assertEqual(
            self.client.get(reverse("common:api_dashboard_drilldown")).status_code, 403
        )
        for name in ("preferences", "preferences_reset"):
            self.assertEqual(
                self.client.post(reverse(f"common:api_dashboard_{name}")).status_code, 403
            )
