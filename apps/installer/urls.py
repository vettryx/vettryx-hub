"""
==============================================================================
Módulo: Roteamento do Instalador (Installer URLs)
Caminho: apps/installer/urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "installer"

urlpatterns = [
    path("", views.SetupRequirementsView.as_view(), name="step_requirements"),
    path("database/", views.SetupDatabaseView.as_view(), name="step_database"),
    path("database/test/", views.SetupDatabaseTestView.as_view(), name="database_test"),
    path("branding/", views.SetupBrandingView.as_view(), name="step_branding"),
    path("admin/", views.SetupAdminView.as_view(), name="step_admin"),
]
