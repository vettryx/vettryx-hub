"""
==============================================================================
Módulo: Roteamento de Segurança Avançada (Security URLs)
Caminho: apps/security/urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "security"

urlpatterns = [
    # Passkeys / WebAuthn
    path(
        "passkeys/register/options/",
        views.PasskeyRegisterOptionsView.as_view(),
        name="passkey_register_options",
    ),
    path(
        "passkeys/register/verify/",
        views.PasskeyRegisterVerifyView.as_view(),
        name="passkey_register_verify",
    ),
    path(
        "passkeys/<int:pk>/delete/",
        views.PasskeyDeleteView.as_view(),
        name="passkey_delete",
    ),
    path(
        "passkeys/login/options/",
        views.PasskeyLoginOptionsView.as_view(),
        name="passkey_login_options",
    ),
    path(
        "passkeys/login/verify/",
        views.PasskeyLoginVerifyView.as_view(),
        name="passkey_login_verify",
    ),
    # Meu Perfil & Ativação por Convite Zero-Knowledge
    path(
        "profile/",
        views.UserProfileView.as_view(),
        name="profile",
    ),
    path(
        "profile/avatar/delete/",
        views.ProfileAvatarDeleteView.as_view(),
        name="profile_avatar_delete",
    ),
    path(
        "profile/sessions/revoke/",
        views.ProfileSessionsRevokeView.as_view(),
        name="profile_sessions_revoke",
    ),
    path(
        "activate/<uidb64>/<str:token>/",
        views.AccountActivateView.as_view(),
        name="account_activate",
    ),
    # Troca de Senha Autenticada (Política de Senhas Fortes + Histórico)
    path(
        "password/change/",
        views.HubPasswordChangeView.as_view(),
        name="password_change",
    ),
    path(
        "password/change/done/",
        views.HubPasswordChangeDoneView.as_view(),
        name="password_change_done",
    ),
    # Esquecimento de Senha Blindado (preserva 2FA e Passkeys)
    path(
        "password/reset/",
        views.HubPasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "password/reset/done/",
        views.HubPasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "password/reset/<uidb64>/<token>/",
        views.HubPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "password/reset/complete/",
        views.HubPasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    # Recuperação Blindada com Quarentena de 48h
    path(
        "recovery/",
        views.RecoveryRequestView.as_view(),
        name="recovery_request",
    ),
    path(
        "recovery/verify/<uuid:token>/",
        views.RecoveryVerifyOTPView.as_view(),
        name="recovery_verify",
    ),
    path(
        "recovery/cancel/<uuid:token>/",
        views.RecoveryCancelView.as_view(),
        name="recovery_cancel",
    ),
    path(
        "recovery/complete/<uuid:token>/",
        views.RecoveryCompleteView.as_view(),
        name="recovery_complete",
    ),
]
