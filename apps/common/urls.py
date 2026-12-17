"""
==============================================================================
Módulo: Roteamento (Common URLs)
Caminho: apps/common/urls.py
==============================================================================

Define as rotas web principais do Hub: Dashboard, Changelog e aliases
retrocompatíveis para as rotas de tema servidas pelo `vettryx-ui-core`.
"""

from django.urls import path
from vettryx_ui_core import views as ui_views

from . import views

app_name = "common"

urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("post-login/", views.PostLoginRedirectView.as_view(), name="post_login_redirect"),
    path(
        "api/dashboard/metrics/",
        views.DashboardMetricsAPIView.as_view(),
        name="api_dashboard_metrics",
    ),
    path(
        "api/dashboard/drilldown/",
        views.DashboardMetricsAPIView.as_view(drilldown=True),
        name="api_dashboard_drilldown",
    ),
    path(
        "api/dashboard/preferences/",
        views.DashboardPreferencesAPIView.as_view(),
        name="api_dashboard_preferences",
    ),
    path(
        "api/dashboard/preferences/reset/",
        views.DashboardPreferencesAPIView.as_view(reset=True),
        name="api_dashboard_preferences_reset",
    ),
    path("changelog/", views.ChangelogListView.as_view(), name="changelog"),
    path("changelog/ack/", views.ChangelogAckAPIView.as_view(), name="changelog_ack"),
    # Aliases retrocompatíveis delegando para o pacote oficial vettryx-ui-core
    path("theme.css", ui_views.ThemeCSSView.as_view(), name="theme_css"),
    path("api/v1/theme/", ui_views.ThemePaletteAPIView.as_view(), name="api_theme"),
    path("settings/theme/", ui_views.BrandThemeUpdateView.as_view(), name="theme_settings"),
    path("settings/theme/reset/", ui_views.BrandThemeResetView.as_view(), name="theme_reset"),
    path(
        "settings/theme/assets/<str:asset_field>/delete/",
        ui_views.BrandThemeAssetDeleteAPIView.as_view(),
        name="theme_asset_delete",
    ),
]
