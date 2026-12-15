"""
==============================================================================
Módulo: Roteamento (Common URLs)
Caminho: apps/common/urls.py
==============================================================================

Define as rotas web principais do Hub: Dashboard e Personalização White-Label.
"""

from django.urls import path

from . import views

app_name = "common"

urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("post-login/", views.PostLoginRedirectView.as_view(), name="post_login_redirect"),
    path("theme.css", views.ThemeCSSView.as_view(), name="theme_css"),
    path("api/v1/theme/", views.ThemePaletteAPIView.as_view(), name="api_theme"),
    path(
        "api/dashboard/metrics/",
        views.DashboardMetricsAPIView.as_view(),
        name="api_dashboard_metrics",
    ),
    path("changelog/", views.ChangelogListView.as_view(), name="changelog"),
    path("changelog/ack/", views.ChangelogAckAPIView.as_view(), name="changelog_ack"),
    path("settings/theme/", views.BrandThemeUpdateView.as_view(), name="theme_settings"),
    path("settings/theme/reset/", views.BrandThemeResetView.as_view(), name="theme_reset"),
    path(
        "settings/theme/assets/<str:asset_field>/delete/",
        views.BrandThemeAssetDeleteAPIView.as_view(),
        name="theme_asset_delete",
    ),
]
