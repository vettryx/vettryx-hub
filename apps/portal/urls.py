"""
==============================================================================
Módulo: Roteamento do Portal do Cliente (Portal URLs)
Caminho: apps/portal/urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "portal"

urlpatterns = [
    path("", views.PortalDashboardView.as_view(), name="dashboard"),
    path("licenses/<uuid:pk>/", views.PortalLicenseDetailView.as_view(), name="license_detail"),
    path(
        "licenses/<uuid:pk>/rotate-key/",
        views.PortalLicenseRotateKeyView.as_view(),
        name="license_rotate_key",
    ),
    path("account/", views.PortalAccountView.as_view(), name="account"),
]
