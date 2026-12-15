"""
==============================================================================
Módulo: Configuração do App (Portal AppConfig)
Caminho: apps/portal/apps.py
==============================================================================
"""

from django.apps import AppConfig


class PortalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "portal"
    verbose_name = "Portal do Cliente"
