"""
==============================================================================
Módulo: Configuração do App (Releases AppConfig)
Caminho: apps/releases/apps.py
==============================================================================
"""

from django.apps import AppConfig


class ReleasesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "releases"
    verbose_name = "Central de Releases"
