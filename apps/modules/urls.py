"""
==============================================================================
Módulo: Roteamento de Módulos (Modules URLs)
Caminho: apps/modules/urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "modules"

urlpatterns = [
    path("", views.ModuleListView.as_view(), name="list"),
    path("new/", views.ModuleCreateView.as_view(), name="create"),
    path("<int:pk>/", views.ModuleDetailView.as_view(), name="detail"),
    path("<int:pk>/safe-update/", views.ModuleSafeUpdateView.as_view(), name="safe_update"),
    path("<int:pk>/edit/", views.ModuleUpdateView.as_view(), name="update"),
    path("<int:pk>/sync-github/", views.ModuleSyncGitHubView.as_view(), name="sync_github"),
    path("<int:pk>/toggle-idle/", views.ModuleToggleIdleView.as_view(), name="toggle_idle"),
    path("<int:pk>/delete/", views.ModuleDeleteView.as_view(), name="delete"),
]
