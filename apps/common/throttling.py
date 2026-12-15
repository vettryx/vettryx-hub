"""
==============================================================================
Módulo: Rate Limiting / Throttling da API M2M
Caminho: apps/common/throttling.py
==============================================================================

Aplica controle de taxa (rate limiting) por `api_key` da licença autenticada
com fallback automático para o endereço IP do cliente.
"""

from licenses.models import License
from rest_framework.throttling import SimpleRateThrottle


class LicenseRateThrottle(SimpleRateThrottle):
    """Throttle padrão da API M2M indexado pela `api_key` da licença."""

    scope = "license_api"

    def get_cache_key(self, request, view):
        if isinstance(request.auth, License):
            ident = f"license:{request.auth.api_key}"
        else:
            ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class TelemetryAPIRateThrottle(LicenseRateThrottle):
    """Throttle dedicado aos endpoints de ingestão de telemetria."""

    scope = "telemetry_api"


class ReleasesAPIRateThrottle(LicenseRateThrottle):
    """Throttle dedicado aos endpoints de verificação e download de releases."""

    scope = "releases_api"


class ReleasesPublishRateThrottle(SimpleRateThrottle):
    """Throttle dedicado ao endpoint CI/CD de publicação automática de releases."""

    scope = "releases_publish"

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": f"ci:{ident}"}
