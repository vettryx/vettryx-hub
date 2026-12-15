"""
==============================================================================
Módulo: Configuração do App de Segurança (Security AppConfig)
Caminho: apps/security/apps.py
==============================================================================
"""

from django.apps import AppConfig


class SecurityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "security"
    verbose_name = "Segurança Avançada & Passkeys"
