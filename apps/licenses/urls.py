"""
==============================================================================
Módulo: Roteamento Web de Licenças (Licenses Web URLs)
Caminho: apps/licenses/urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "licenses_web"

urlpatterns = [
    path("", views.LicenseListView.as_view(), name="list"),
    path("new/", views.LicenseCreateView.as_view(), name="create"),
    path("<uuid:pk>/", views.LicenseDetailView.as_view(), name="detail"),
    path("<uuid:pk>/edit/", views.LicenseUpdateView.as_view(), name="update"),
    path("<uuid:pk>/delete/", views.LicenseDeleteView.as_view(), name="delete"),
    path("<uuid:pk>/rotate-key/", views.LicenseRotateKeyView.as_view(), name="rotate_key"),
    path(
        "<uuid:pk>/toggle-module/<int:module_id>/",
        views.LicenseToggleModuleView.as_view(),
        name="toggle_module",
    ),
]
