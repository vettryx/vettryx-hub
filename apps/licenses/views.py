"""
==============================================================================
Módulo: Visualizações e Controladores (Views)
Caminho: apps/licenses/views.py
==============================================================================

Contém a lógica de apresentação e os endpoints da API para as licenças.
"""

from modules.models import Module
from rest_framework.response import Response
from rest_framework.views import APIView


class LicenseSyncAPIView(APIView):
    """
    Endpoint: GET /api/v1/licenses/sync/ (Issue #8)

    Como configuramos a segurança globalmente no settings.py, se o código
    chegar nesta função, é 100% garantido que o token Bearer é válido e
    que a licença está ativa. O objeto da licença já estará disponível
    automaticamente dentro de `request.auth`.
    """

    def get(self, request, *args, **kwargs):
        # A licença que passou pela barreira de segurança (Bearer Token)
        license_obj = request.auth

        # 1. Busca os módulos HABILITADOS para esta licença específica (sem N+1)
        enabled_permissions = license_obj.permissions.filter(
            is_enabled=True,
            idle=False,
            module__idle=False,
        ).select_related("module", "module__platform", "module__module_type")

        modules_enabled = [
            {
                "slug": perm.module.slug,
                "name": perm.module.name,
            }
            for perm in enabled_permissions
        ]

        # 2. Busca TODOS os módulos DISPONÍVEIS no catálogo (ativos, sem N+1)
        # O WordPress pode usar isso para exibir um "Catálogo de Upsell" no painel do cliente
        active_modules = Module.objects.filter(idle=False).select_related(
            "platform",
            "module_type",
        )
        modules_available = [
            {
                "slug": mod.slug,
                "name": mod.name,
                "platform": mod.platform.name,
                "type": mod.module_type.name,
            }
            for mod in active_modules
        ]

        # 3. Monta o Payload JSON refletindo o status real da licença
        payload = {
            "license": {
                "status": license_obj.status,
                "site_url": license_obj.site_url,
                "expiration_date": license_obj.expiration_date,
            },
            "modules_enabled": modules_enabled,
            "modules_available": modules_available,
        }

        # O DRF (Response) converte esse dicionário Python em JSON automaticamente, retornando HTTP 200 OK
        return Response(payload)
