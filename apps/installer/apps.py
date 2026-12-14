"""
==============================================================================
Módulo: Configuração do App (Installer AppConfig)
Caminho: apps/installer/apps.py
==============================================================================
"""

from django.apps import AppConfig


class InstallerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "installer"
    verbose_name = "Instalador Gráfico (Setup Wizard)"
