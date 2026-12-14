"""
==============================================================================
Módulo: Administração da Central de Releases (Releases Admin)
Caminho: apps/releases/admin.py
==============================================================================
"""

from django.contrib import admin

from .models import Release, ReleaseDownloadLog


@admin.register(Release)
class ReleaseAdmin(admin.ModelAdmin):
    list_display = (
        "module",
        "version",
        "channel",
        "is_published",
        "is_mandatory",
        "file_size",
        "published_at",
        "idle",
    )
    list_filter = ("channel", "is_published", "is_mandatory", "idle", "module")
    search_fields = ("module__name", "module__slug", "version", "sha256")
    ordering = ("-created_at",)
    readonly_fields = ("sha256", "file_size", "created_at", "updated_at")


@admin.register(ReleaseDownloadLog)
class ReleaseDownloadLogAdmin(admin.ModelAdmin):
    list_display = ("release", "license", "ip_address", "downloaded_at")
    list_filter = ("downloaded_at", "release__module")
    search_fields = ("license__site_url", "release__version", "ip_address", "user_agent")
    ordering = ("-downloaded_at",)
    readonly_fields = ("release", "license", "ip_address", "user_agent", "downloaded_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
