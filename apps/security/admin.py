"""
==============================================================================
Módulo: Administração de Segurança Avançada (Security Admin)
Caminho: apps/security/admin.py
==============================================================================
"""

from django.contrib import admin

from .models import (
    PasswordHistory,
    SecurityAuditLog,
    SecurityRecoveryRequest,
    UserSecurityState,
    WebAuthnCredential,
)


@admin.register(UserSecurityState)
class UserSecurityStateAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "job_title",
        "phone",
        "must_change_password",
        "password_changed_at",
        "invite_expires_at",
        "updated_at",
    )
    list_filter = ("must_change_password",)
    search_fields = ("user__username", "user__email", "job_title", "phone")
    readonly_fields = ("invite_token_hash", "updated_at")


@admin.register(PasswordHistory)
class PasswordHistoryAdmin(admin.ModelAdmin):
    list_display = ("user", "created_at")
    search_fields = ("user__username", "user__email")
    readonly_fields = ("user", "password_hash", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(WebAuthnCredential)
class WebAuthnCredentialAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "sign_count", "is_active", "last_used_at", "created_at")
    list_filter = ("is_active", "created_at")
    search_fields = ("name", "user__username", "user__email", "aaguid")
    readonly_fields = ("credential_id", "public_key", "sign_count", "aaguid", "last_used_at", "created_at")


@admin.register(SecurityRecoveryRequest)
class SecurityRecoveryRequestAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "status",
        "email_otp_attempts",
        "unlocks_at",
        "requested_ip",
        "created_at",
        "resolved_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("user__username", "user__email", "requested_ip")
    readonly_fields = (
        "action_token",
        "email_otp_hash",
        "email_otp_attempts",
        "email_otp_expires_at",
        "unlocks_at",
        "requested_ip",
        "created_at",
        "resolved_at",
    )


@admin.register(SecurityAuditLog)
class SecurityAuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "event_type", "ip_address", "description")
    list_filter = ("event_type", "created_at")
    search_fields = ("user__username", "user__email", "description", "ip_address")
    readonly_fields = ("user", "event_type", "description", "ip_address", "user_agent", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
