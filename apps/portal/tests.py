"""
==============================================================================
Módulo: Testes Automatizados do Portal do Cliente (Portal Tests)
Caminho: apps/portal/tests.py
==============================================================================

Cobre isolamento Anti-IDOR, separação Staff vs. Cliente, acessos inativos,
roteamento pós-login, RBAC (`owner` vs `member`), gestão de acessos pelo Staff
e bloqueio durante Setup Wizard.
"""

import re
import shutil
import tempfile
import uuid
from pathlib import Path

from clients.models import Client, ClientContact
from common.models import AuxContactType, AuxModuleType, AuxPlatform
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from licenses.models import License, LicenseModulePermission
from modules.models import Module
from releases.models import Release
from rest_framework import status
from security.models import SecurityAuditLog

from portal.models import ClientUser

User = get_user_model()


class PortalIsolationAndRBACTests(TestCase):
    """Cobre Anti-IDOR, Staff vs Cliente, acessos inativos e Owner vs Member."""

    def setUp(self):
        self._tmp_media = tempfile.mkdtemp(prefix="vettryx_portal_media_")
        self._media_override = override_settings(MEDIA_ROOT=self._tmp_media)
        self._media_override.enable()
        self.addCleanup(self._cleanup_media)

        self.staff_user = User.objects.create_user(username="staff_admin", is_staff=True)
        self.orphan_user = User.objects.create_user(username="orphan_user", is_staff=False)

        self.client_a = Client.objects.create(name="Empresa Alpha", fantasy_name="Alpha")
        self.client_b = Client.objects.create(name="Empresa Beta", fantasy_name="Beta")

        contact_type = AuxContactType.objects.create(name="E-mail Corporativo")
        ClientContact.objects.create(
            client=self.client_a,
            contact_type=contact_type,
            value="contato@alpha.com.br",
        )

        self.owner_a_user = User.objects.create_user(username="owner_alpha", is_staff=False)
        self.owner_a_profile = ClientUser.objects.create(
            user=self.owner_a_user,
            client=self.client_a,
            role=ClientUser.Role.OWNER,
        )

        self.member_a_user = User.objects.create_user(username="member_alpha", is_staff=False)
        self.member_a_profile = ClientUser.objects.create(
            user=self.member_a_user,
            client=self.client_a,
            role=ClientUser.Role.MEMBER,
        )

        self.license_a = License.objects.create(
            client=self.client_a,
            site_url="https://alpha.com.br",
            installed_version="1.0.0",
            platform_version="WP 6.7 / PHP 8.3",
            last_seen_at=timezone.now(),
        )
        self.license_b = License.objects.create(
            client=self.client_b,
            site_url="https://beta.com.br",
        )

        platform = AuxPlatform.objects.create(name="WordPress")
        platform_saas = AuxPlatform.objects.create(name="SaaS Web")
        core_type = AuxModuleType.objects.create(name="Core")
        addon_type = AuxModuleType.objects.create(name="Addon")
        self.mod_contracted = Module.objects.create(
            name="VETTRYX WP Core",
            platform=platform,
            module_type=core_type,
            slug="vettryx-wp-core",
        )
        self.mod_expansion = Module.objects.create(
            name="VETTRYX Analytics Pro",
            platform=platform,
            module_type=addon_type,
            parent_core=self.mod_contracted,
            slug="vettryx-analytics-pro",
        )
        self.mod_other_core = Module.objects.create(
            name="VETTRYX OS Core",
            platform=platform_saas,
            module_type=core_type,
            slug="vettryx-os-core",
        )
        self.mod_other_platform_addon = Module.objects.create(
            name="VETTRYX OS Fiscal",
            platform=platform_saas,
            module_type=addon_type,
            parent_core=self.mod_other_core,
            slug="vettryx-os-fiscal",
        )

        self.license_a.core_module = self.mod_contracted
        self.license_a.save(update_fields=["core_module"])

        LicenseModulePermission.objects.create(
            license=self.license_a,
            module=self.mod_contracted,
            is_enabled=True,
        )
        Release.objects.create(
            module=self.mod_contracted,
            version="1.2.0",
            package_file=SimpleUploadedFile("wp-1.2.0.zip", b"PK\x03\x04v120"),
            is_published=True,
        )

    def _cleanup_media(self):
        self._media_override.disable()
        shutil.rmtree(self._tmp_media, ignore_errors=True)

    def test_anti_idor_blocks_other_clients_license_detail_and_key_rotation(self):
        self.client.force_login(self.owner_a_user)

        # Cliente A tentando ver detalhe da licença do Cliente B -> 404
        resp_detail = self.client.get(
            reverse("portal:license_detail", args=[self.license_b.pk])
        )
        self.assertEqual(resp_detail.status_code, status.HTTP_404_NOT_FOUND)

        # Cliente A tentando rotacionar API Key do Cliente B -> 404 e chave preservada
        original_b_key = self.license_b.api_key
        resp_rotate = self.client.post(
            reverse("portal:license_rotate_key", args=[self.license_b.pk])
        )
        self.assertEqual(resp_rotate.status_code, status.HTTP_404_NOT_FOUND)
        self.license_b.refresh_from_db()
        self.assertEqual(self.license_b.api_key, original_b_key)

    def test_portal_user_is_redirected_away_from_all_internal_staff_routes(self):
        self.client.force_login(self.owner_a_user)
        portal_home = reverse("portal:dashboard")

        internal_urls = [
            reverse("common:dashboard"),
            reverse("clients:list"),
            reverse("modules:list"),
            reverse("licenses_web:list"),
            reverse("releases_web:list"),
            reverse("telemetry_web:list"),
        ]
        for url in internal_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
            self.assertEqual(resp["Location"], portal_home)

        # Personalização White-Label (vettryx-ui-core) bloqueia não-staff com 403 Forbidden
        theme_resp = self.client.get(reverse("vettryx_ui:theme_settings"))
        self.assertEqual(theme_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_non_staff_without_profile_and_inactive_access_receive_403(self):
        # Usuário sem vínculo recebe 403 tanto na Hub quanto no Portal
        self.client.force_login(self.orphan_user)
        self.assertEqual(
            self.client.get(reverse("common:dashboard")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(reverse("portal:dashboard")).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # ClientUser com idle=True recebe 403
        self.owner_a_profile.idle = True
        self.owner_a_profile.save(update_fields=["idle"])
        self.client.force_login(self.owner_a_user)
        self.assertEqual(
            self.client.get(reverse("portal:dashboard")).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Reativa perfil mas inativa o Client -> também recebe 403
        self.owner_a_profile.idle = False
        self.owner_a_profile.save(update_fields=["idle"])
        self.client_a.idle = True
        self.client_a.save(update_fields=["idle"])
        self.assertEqual(
            self.client.get(reverse("portal:dashboard")).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_post_login_routing_and_staff_redirect_from_portal(self):
        # Staff -> Dashboard interno (/)
        self.client.force_login(self.staff_user)
        resp_staff = self.client.get(reverse("common:post_login_redirect"))
        self.assertRedirects(resp_staff, reverse("common:dashboard"))

        # Staff sem perfil de cliente tentando acessar /portal/ -> redirecionado para /
        resp_staff_portal = self.client.get(reverse("portal:dashboard"))
        self.assertRedirects(resp_staff_portal, reverse("common:dashboard"))

        # Cliente do portal -> Dashboard do portal (/portal/)
        self.client.force_login(self.owner_a_user)
        resp_client = self.client.get(reverse("common:post_login_redirect"))
        self.assertRedirects(resp_client, reverse("portal:dashboard"))

    def test_owner_can_view_portal_and_rotate_key_while_member_gets_403(self):
        # Owner acessa dashboard, detalhe (com vitrine de expansão e update badge) e conta
        self.client.force_login(self.owner_a_user)

        dash_resp = self.client.get(reverse("portal:dashboard"))
        self.assertEqual(dash_resp.status_code, status.HTTP_200_OK)
        self.assertContains(dash_resp, "https://alpha.com.br")
        self.assertNotContains(dash_resp, "https://beta.com.br")
        self.assertEqual(dash_resp.context["kpis"]["active_licenses"], 1)
        self.assertEqual(dash_resp.context["kpis"]["online_instances"], 1)
        self.assertEqual(dash_resp.context["kpis"]["contracted_modules"], 1)
        self.assertEqual(dash_resp.context["kpis"]["updates_available"], 1)

        detail_url = reverse("portal:license_detail", args=[self.license_a.pk])
        detail_resp = self.client.get(detail_url)
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertContains(detail_resp, "VETTRYX WP Core")
        self.assertContains(detail_resp, "VETTRYX Analytics Pro")
        # Vitrine de expansão não pode exibir addons de outro Core/plataforma
        self.assertNotContains(detail_resp, "VETTRYX OS Fiscal")
        self.assertContains(detail_resp, "Atualização disponível")
        self.assertContains(detail_resp, "Rotacionar API Key")

        account_resp = self.client.get(reverse("portal:account"))
        self.assertEqual(account_resp.status_code, status.HTTP_200_OK)
        self.assertContains(account_resp, "contato@alpha.com.br")

        # Owner consegue rotacionar a própria chave
        old_key = self.license_a.api_key
        rotate_url = reverse("portal:license_rotate_key", args=[self.license_a.pk])
        rotate_resp = self.client.post(rotate_url, follow=True)
        self.assertEqual(rotate_resp.status_code, status.HTTP_200_OK)
        self.license_a.refresh_from_db()
        self.assertNotEqual(self.license_a.api_key, old_key)

        # Member vê detalhe sem botão de rotação e recebe 403 no POST
        self.client.force_login(self.member_a_user)
        member_detail = self.client.get(detail_url)
        self.assertEqual(member_detail.status_code, status.HTTP_200_OK)
        self.assertNotContains(member_detail, "Rotacionar API Key")

        key_before_member = self.license_a.api_key
        member_rotate = self.client.post(rotate_url)
        self.assertEqual(member_rotate.status_code, status.HTTP_403_FORBIDDEN)
        self.license_a.refresh_from_db()
        self.assertEqual(self.license_a.api_key, key_before_member)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_staff_manages_client_portal_users_zero_knowledge_and_toggle(self):
        self.client.force_login(self.staff_user)

        create_url = reverse("clients:portal_user_create", args=[self.client_b.pk])
        get_form = self.client.get(create_url)
        self.assertEqual(get_form.status_code, status.HTTP_200_OK)
        self.assertNotContains(get_form, 'name="password"')

        # 1. Modo invite_link (Zero-Knowledge)
        create_resp = self.client.post(
            create_url,
            data={
                "username": "novo_cliente_beta",
                "email": "beta@empresa.com.br",
                "first_name": "Responsável Beta",
                "role": ClientUser.Role.OWNER,
                "activation_mode": "invite_link",
            },
            follow=True,
        )
        self.assertEqual(create_resp.status_code, status.HTTP_200_OK)
        self.assertContains(create_resp, "novo_cliente_beta")
        self.assertContains(create_resp, "/account/activate/")

        new_user = User.objects.get(username="novo_cliente_beta")
        self.assertFalse(new_user.is_staff)
        self.assertFalse(new_user.is_superuser)
        self.assertFalse(new_user.has_usable_password())
        access = ClientUser.objects.get(user=new_user, client=self.client_b)
        self.assertFalse(access.idle)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=new_user,
                event_type=SecurityAuditLog.EventType.ACCOUNT_INVITE_SENT,
            ).exists()
        )

        # Ativação pública do cliente pelo link do e-mail
        match = re.search(r"/account/activate/([^/\s]+)/([^/\s]+)/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        activate_url = reverse(
            "security:account_activate",
            kwargs={"uidb64": match.group(1), "token": match.group(2)},
        )
        self.client.logout()
        strong_pwd = f"Portal#Sec9{uuid.uuid4().hex[:6]}!"
        act_resp = self.client.post(
            activate_url,
            data={"new_password1": strong_pwd, "new_password2": strong_pwd},
        )
        self.assertRedirects(act_resp, reverse("two_factor:profile"), fetch_redirect_response=False)
        new_user.refresh_from_db()
        self.assertTrue(new_user.check_password(strong_pwd))

        # 2. Modo temp_password (16 chars forte + força troca no 1º login)
        self.client.force_login(self.staff_user)
        temp_resp = self.client.post(
            create_url,
            data={
                "username": "contingencia_beta",
                "email": "contingencia@empresa.com.br",
                "first_name": "Contingência",
                "role": ClientUser.Role.MEMBER,
                "activation_mode": "temp_password",
            },
            follow=True,
        )
        self.assertEqual(temp_resp.status_code, status.HTTP_200_OK)
        temp_user = User.objects.get(username="contingencia_beta")
        self.assertTrue(temp_user.security_state.must_change_password)
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                user=temp_user,
                event_type=SecurityAuditLog.EventType.TEMP_PASSWORD_ISSUED,
            ).exists()
        )

        # Força troca no 1º login via ForcePasswordChangeMiddleware
        self.client.force_login(temp_user)
        portal_blocked = self.client.get(reverse("portal:dashboard"))
        self.assertRedirects(
            portal_blocked,
            reverse("security:password_change"),
            fetch_redirect_response=False,
        )

        # 3. Toggle inativação pelo staff
        self.client.force_login(self.staff_user)
        toggle_url = reverse(
            "clients:portal_user_toggle",
            args=[self.client_b.pk, access.pk],
        )
        toggle_resp = self.client.post(toggle_url, follow=True)
        self.assertEqual(toggle_resp.status_code, status.HTTP_200_OK)
        access.refresh_from_db()
        self.assertTrue(access.idle)

    def test_portal_route_redirects_to_setup_when_instance_uninstalled(self):
        tmp_dir = Path(tempfile.mkdtemp(prefix="vettryx_portal_setup_"))
        self.addCleanup(lambda: shutil.rmtree(tmp_dir, ignore_errors=True))
        with override_settings(
            SETUP_WIZARD_BYPASS=False,
            INSTANCE_CONFIG_PATH=tmp_dir / "instance.json",
        ):
            resp = self.client.get(reverse("portal:dashboard"))
            self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
            self.assertEqual(resp["Location"], "/setup/")
