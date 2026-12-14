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
    path("<int:pk>/edit/", views.ModuleUpdateView.as_view(), name="update"),
    path("<int:pk>/toggle-idle/", views.ModuleToggleIdleView.as_view(), name="toggle_idle"),
    path("<int:pk>/delete/", views.ModuleDeleteView.as_view(), name="delete"),
]
