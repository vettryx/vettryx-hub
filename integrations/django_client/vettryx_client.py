"""
==============================================================================
Módulo: Cliente Python Oficial do VETTRYX Hub
Caminho: integrations/django_client/vettryx_client.py
==============================================================================

Cliente HTTP leve (apenas `requests` + stdlib) pronto para acoplamento em
produtos Django (ex.: RN Pinturas) consumindo os endpoints v1 do VETTRYX Hub:
  - Sincronização de licença e feature flags
  - Envio de heartbeat
  - Envio de telemetria remota
  - Verificação e download seguro de updates com validação SHA-256
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests

DOWNLOAD_CHUNK_SIZE = 65536
HTTP_UNAUTHORIZED = 401
HTTP_FORBIDDEN = 403
HTTP_ERROR_THRESHOLD = 400


class VettryxHubError(Exception):
    """Erro base de comunicação ou resposta inesperada do VETTRYX Hub."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class VettryxAuthError(VettryxHubError):
    """Erro de autenticação ou permissão de licença (HTTP 401 / 403)."""


class VettryxIntegrityError(VettryxHubError):
    """Falha na validação do checksum SHA-256 do pacote baixado."""


class VettryxHubClient:
    """Cliente oficial para comunicação M2M autenticada por `api_key` com o VETTRYX Hub."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: int = 10,
        session: requests.Session | None = None,
    ) -> None:
        clean_base = (base_url or "").strip().rstrip("/")
        if not clean_base:
            raise ValueError("O parâmetro 'base_url' é obrigatório.")
        if not (api_key or "").strip():
            raise ValueError("O parâmetro 'api_key' é obrigatório.")

        self.base_url = clean_base
        self.api_key = api_key.strip()
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "application/json",
                "User-Agent": "VettryxHubClient/1.0",
            }
        )

    def _build_url(self, path_or_url: str) -> str:
        if path_or_url.startswith(("http://", "https://")):
            return path_or_url
        return urljoin(f"{self.base_url}/", path_or_url.lstrip("/"))

    def _handle_error_response(self, response: requests.Response) -> None:
        if response.status_code < HTTP_ERROR_THRESHOLD:
            return

        detail = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = str(body.get("detail") or body.get("message") or "")
        except ValueError:
            detail = response.text[:200].strip()

        message = detail or f"Erro HTTP {response.status_code} ao comunicar com o VETTRYX Hub."
        if response.status_code in (HTTP_UNAUTHORIZED, HTTP_FORBIDDEN):
            raise VettryxAuthError(message, status_code=response.status_code)
        raise VettryxHubError(message, status_code=response.status_code)

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = self._build_url(path)
        try:
            response = self.session.request(
                method,
                url,
                params=params,
                json=json_body,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise VettryxHubError(f"Falha de rede ao acessar {url}: {exc}") from exc

        self._handle_error_response(response)
        try:
            return response.json()
        except ValueError as exc:
            raise VettryxHubError(
                f"Resposta JSON inválida recebida de {url}.",
                status_code=response.status_code,
            ) from exc

    def sync_license(self) -> dict[str, Any]:
        """Consulta status da licença, dados do cliente e módulos habilitados/disponíveis."""
        return self._request_json("GET", "/api/v1/licenses/sync/")

    def send_heartbeat(
        self,
        installed_version: str = "",
        platform_version: str = "",
        environment: str = "production",
        site_url: str = "",
    ) -> dict[str, Any]:
        """Envia sinal de vida da instância e atualiza metadados no Hub."""
        payload: dict[str, Any] = {"environment": environment}
        if installed_version:
            payload["installed_version"] = installed_version
        if platform_version:
            payload["platform_version"] = platform_version
        if site_url:
            payload["site_url"] = site_url
        return self._request_json("POST", "/api/v1/licenses/heartbeat/", json_body=payload)

    def send_telemetry(
        self,
        message: str,
        level: str = "INFO",
        module_slug: str = "",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Registra um evento ou erro remoto no endpoint de telemetria."""
        body: dict[str, Any] = {
            "level": level,
            "message": message,
        }
        if module_slug:
            body["module_slug"] = module_slug
        if payload is not None:
            body["payload"] = payload
        return self._request_json("POST", "/api/v1/telemetry/logs/", json_body=body)

    def check_update(
        self,
        module_slug: str,
        current_version: str,
        channel: str = "stable",
    ) -> dict[str, Any]:
        """Verifica se há atualização publicada para o módulo informado."""
        return self._request_json(
            "GET",
            "/api/v1/releases/check/",
            params={
                "module": module_slug,
                "current_version": current_version,
                "channel": channel,
            },
        )

    def download_update(
        self,
        download_url: str,
        dest_path: Path,
        expected_sha256: str | None = None,
    ) -> Path:
        """
        Baixa o pacote de atualização em streaming, calcula o SHA-256 em chunks e
        remove o arquivo imediatamente levantando `VettryxIntegrityError` se o hash
        não conferir com `expected_sha256` ou com o header `X-Package-SHA256`.
        """
        target = Path(dest_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        url = self._build_url(download_url)

        try:
            response = self.session.request(
                "GET",
                url,
                stream=True,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise VettryxHubError(f"Falha de rede ao baixar atualização de {url}: {exc}") from exc

        try:
            self._handle_error_response(response)
            header_sha256 = (response.headers.get("X-Package-SHA256") or "").strip().lower()
            hasher = hashlib.sha256()

            with target.open("wb") as file_obj:
                for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                    if chunk:
                        file_obj.write(chunk)
                        hasher.update(chunk)

            computed_sha256 = hasher.hexdigest().lower()
            self._verify_hashes(target, computed_sha256, expected_sha256, header_sha256)
        except VettryxHubError:
            target.unlink(missing_ok=True)
            raise
        except Exception as exc:
            target.unlink(missing_ok=True)
            raise VettryxHubError(f"Erro ao gravar pacote baixado: {exc}") from exc
        finally:
            response.close()

        return target

    @staticmethod
    def _verify_hashes(
        target: Path,
        computed_sha256: str,
        expected_sha256: str | None,
        header_sha256: str,
    ) -> None:
        if expected_sha256 and computed_sha256 != expected_sha256.strip().lower():
            target.unlink(missing_ok=True)
            raise VettryxIntegrityError(
                "Checksum SHA-256 divergente do valor esperado para o pacote."
            )
        if header_sha256 and computed_sha256 != header_sha256:
            target.unlink(missing_ok=True)
            raise VettryxIntegrityError(
                "Checksum SHA-256 divergente do cabeçalho X-Package-SHA256."
            )
