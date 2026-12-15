"""
==============================================================================
Módulo: Administração do Portal do Cliente (Portal Admin)
Caminho: apps/portal/admin.py
==============================================================================
"""

from django.contrib import admin

from .models import ClientUser


@admin.register(ClientUser)
class ClientUserAdmin(admin.ModelAdmin):
    list_display = ("user", "client", "role", "idle", "created_at")
    list_filter = ("role", "idle", "client")
    search_fields = ("user__username", "user__email", "client__name", "client__uid")
    ordering = ("client__name", "user__username")
    readonly_fields = ("created_at", "updated_at")
