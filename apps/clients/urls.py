"""
==============================================================================
Módulo: Roteamento de Clientes (Clients URLs)
Caminho: apps/clients/urls.py
==============================================================================
"""

from django.urls import path
from portal import views as portal_views

from . import views

app_name = "clients"

urlpatterns = [
    path("", views.ClientListView.as_view(), name="list"),
    path("new/", views.ClientCreateView.as_view(), name="create"),
    path("api/cep/<str:cep>/", views.ClientCepLookupView.as_view(), name="api_cep_lookup"),
    path(
        "api/address-search/",
        views.ClientAddressSearchView.as_view(),
        name="api_address_search",
    ),
    path(
        "<int:client_pk>/contacts/<int:contact_pk>/delete/",
        views.ClientContactDeleteAPIView.as_view(),
        name="contact_delete",
    ),
    path("<int:pk>/", views.ClientDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.ClientUpdateView.as_view(), name="update"),
    path("<int:pk>/toggle-idle/", views.ClientToggleIdleView.as_view(), name="toggle_idle"),
    path("<int:pk>/delete/", views.ClientDeleteView.as_view(), name="delete"),
    path(
        "<int:pk>/portal-users/new/",
        portal_views.ClientPortalUserCreateView.as_view(),
        name="portal_user_create",
    ),
    path(
        "<int:pk>/portal-users/<int:access_pk>/toggle/",
        portal_views.ClientPortalUserToggleIdleView.as_view(),
        name="portal_user_toggle",
    ),
]
