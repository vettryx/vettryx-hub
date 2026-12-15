"""
==============================================================================
Módulo: Roteamento de Gestão de Usuários (/users/)
Caminho: apps/security/users_urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "users"

urlpatterns = [
    path("", views.UserListView.as_view(), name="list"),
    path("new/", views.StaffUserCreateView.as_view(), name="create"),
    path("<int:pk>/edit/", views.StaffUserUpdateView.as_view(), name="update"),
    path("<int:pk>/toggle-active/", views.UserToggleActiveView.as_view(), name="toggle_active"),
    path("<int:pk>/force-reset/", views.UserForceResetView.as_view(), name="force_reset"),
]
