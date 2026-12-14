"""
==============================================================================
Módulo: Roteamento Web de Releases (Releases Web URLs)
Caminho: apps/releases/urls.py
==============================================================================
"""

from django.urls import path

from . import views

app_name = "releases_web"

urlpatterns = [
    path("", views.ReleaseListView.as_view(), name="list"),
    path("new/", views.ReleaseCreateView.as_view(), name="create"),
    path("<int:pk>/", views.ReleaseDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.ReleaseUpdateView.as_view(), name="update"),
    path("<int:pk>/toggle-publish/", views.ReleaseTogglePublishView.as_view(), name="toggle_publish"),
    path("<int:pk>/delete/", views.ReleaseDeleteView.as_view(), name="delete"),
]
