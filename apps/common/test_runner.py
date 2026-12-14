"""
==============================================================================
Módulo: Test Runner Customizado
Caminho: apps/common/test_runner.py
==============================================================================

Permite que `python manage.py test` sem argumentos descubra automaticamente
todos os aplicativos locais hospedados no diretório `apps/`.
"""

from django.conf import settings
from django.test.runner import DiscoverRunner


class AppsDiscoverRunner(DiscoverRunner):
    """Descobre automaticamente os apps locais em `apps/` quando sem labels."""

    def build_suite(self, test_labels=None, **kwargs):
        if not test_labels:
            apps_dir = settings.BASE_DIR / "apps"
            test_labels = [
                app_dir.name
                for app_dir in sorted(apps_dir.iterdir())
                if app_dir.is_dir() and (app_dir / "__init__.py").exists()
            ]
        return super().build_suite(test_labels=test_labels, **kwargs)
