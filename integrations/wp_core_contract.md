# Contrato de Integração v1 — VETTRYX Hub ↔ `vettryx-wp-core`

Este documento especifica o contrato técnico oficial dos **5 endpoints REST v1** da **VETTRYX Hub** para integração com o plugin WordPress `vettryx-wp-core` (licenciamento, heartbeat, telemetria e auto-update em 1 clique).

---

## 1. Autenticação & Cabeçalhos Obrigatórios

Todos os endpoints `/api/v1/...` exigem autenticação Machine-to-Machine (M2M) usando a `api_key` rotacionável da licença:

```http
Authorization: Bearer <VETTRYX_LICENSE_KEY>
Accept: application/json
Content-Type: application/json
User-Agent: VETTRYX-WP-Core/<versao> (WordPress/<wp_version>; PHP/<php_version>)
```

### Configuração recomendada no `wp-config.php`

```php
define('VETTRYX_HUB_URL', 'https://hub.vettryx.com.br');
define('VETTRYX_LICENSE_KEY', '<uuid-da-api-key>');
```

### Códigos de Erro Padrão

| HTTP | Significado | Ação recomendada no cliente |
| :--- | :--- | :--- |
| `400` | Parâmetros ausentes, SemVer inválida, `environment` inválido ou payload malformado | Registrar erro local e revisar payload |
| `401` | Token ausente/malformado, chave revogada/rotacionada, licença inativa/expirada ou cliente inativo | Exibir alerta no painel WP para atualizar `VETTRYX_LICENSE_KEY` |
| `403` | Licença válida, porém sem `LicenseModulePermission` ativa para o módulo solicitado | Bloquear recurso/update do módulo e exibir opção de upgrade |
| `404` | Módulo ou release publicada não encontrada | Ignorar update ou exibir aviso de módulo indisponível |
| `503` | Instância do Hub ainda não concluída no Setup Wizard (`/setup/`) | Tentar novamente mais tarde (backoff) |

---

## 2. Endpoints da API v1

### 2.1. `GET /api/v1/licenses/sync/`

Valida a licença, atualiza automaticamente `last_seen_at`, retorna os dados do cliente, módulos habilitados e o catálogo completo para upsell.

**Resposta `200 OK`:**

```json
{
  "client": {
    "uid": "000.001",
    "name": "EMPRESA CLIENTE LTDA"
  },
  "license": {
    "status": "active",
    "site_url": "https://cliente.com.br",
    "expiration_date": "2027-01-01T00:00:00Z"
  },
  "modules_enabled": [
    { "slug": "vettryx-wp-core", "name": "VETTRYX WP Core" }
  ],
  "modules_available": [
    {
      "slug": "vettryx-wp-core",
      "name": "VETTRYX WP Core",
      "platform": "WordPress",
      "type": "Core"
    }
  ]
}
```

---

### 2.2. `POST /api/v1/licenses/heartbeat/`

Deve ser disparado via WP-Cron (recomendado: a cada 6–12 horas) para manter o status da instância como **Online** no Hub e atualizar versões instaladas.

**Corpo JSON (campos opcionais):**

```json
{
  "installed_version": "1.2.0",
  "platform_version": "WP 6.7 / PHP 8.3",
  "environment": "production",
  "site_url": "https://cliente.com.br"
}
```

Valores aceitos em `environment`: `production`, `staging`, `development`.

**Resposta `200 OK`:**

```json
{
  "status": "ok",
  "license_status": "active",
  "connection_status": "online",
  "server_time": "2026-12-14T20:15:00+00:00"
}
```

---

### 2.3. `POST /api/v1/telemetry/logs/`

Envia erros PHP, avisos ou trilhas de auditoria remotamente.

**Corpo JSON:**

```json
{
  "level": "ERR",
  "module_slug": "vettryx-wp-core",
  "message": "Falha ao processar webhook",
  "payload": {
    "php_version": "8.3",
    "wp_version": "6.7",
    "trace": "..."
  }
}
```

Valores aceitos em `level`: `INFO`, `WARN`, `ERR`, `AUDIT`.

**Resposta `201 Created`:**

```json
{
  "status": "success",
  "message": "Log registrado com sucesso."
}
```

---

### 2.4. `GET /api/v1/releases/check/`

Verifica se existe uma nova versão publicada (comparação SemVer 2.0) para um módulo autorizado na licença.

**Query Params:**

- `module` *(obrigatório)*: slug do módulo (ex.: `vettryx-wp-core`)
- `current_version` *(obrigatório)*: SemVer instalada (ex.: `1.0.0`)
- `channel` *(opcional, padrão `stable`)*: `stable`, `rc` ou `beta`

**Resposta `200 OK`:**

```json
{
  "module": "vettryx-wp-core",
  "channel": "stable",
  "current_version": "1.0.0",
  "latest_version": "1.2.0",
  "update_available": true,
  "is_mandatory": false,
  "min_platform_version": "6.5",
  "changelog": "Correções de segurança e melhoria de performance.",
  "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "file_size": 123456,
  "published_at": "2026-12-14T18:00:00Z",
  "download_url": "https://hub.vettryx.com.br/api/v1/releases/1/download/"
}
```

*(Quando não houver release publicada no canal, retorna `update_available: false`, `latest_version: null` e `download_url: null`.)*

---

### 2.5. `GET /api/v1/releases/<id>/download/`

Faz streaming do arquivo do pacote (`.zip`, `.tar.gz`, `.tgz`), registra auditoria em `ReleaseDownloadLog` e devolve o cabeçalho de integridade:

```http
Content-Disposition: attachment; filename="vettryx-wp-core-1.2.0.zip"
X-Package-SHA256: <hex-sha256-64-chars>
```

---

## 3. Mapeamento para Hooks do WordPress (`vettryx-wp-core`)

### 3.1. `pre_set_site_transient_update_plugins`

1. Consulte `GET /api/v1/releases/check/?module=<slug>&current_version=<versao_atual>` (recomendado cachear o resultado em transient por 6 horas).
2. Quando `update_available === true`, preencha `$transient->response[$plugin_file]` com:

| Campo do Objeto WP (`stdClass`) | Origem na Resposta do Hub |
| :--- | :--- |
| `slug` | `module` |
| `plugin` | `<plugin_dir>/<plugin_file>.php` (ex.: `vettryx-wp-core/vettryx-wp-core.php`) |
| `new_version` | `latest_version` |
| `url` | URL do painel/site do produto (`VETTRYX_HUB_URL`) |
| `package` | `download_url` |
| `requires` | `min_platform_version` |

### 3.2. `plugins_api` (Modal "Ver detalhes da versão")

1. Intercepte quando `$action === 'plugin_information'` e `$args->slug === <module_slug>`.
2. Retorne um objeto `stdClass` populado a partir do cache de `/api/v1/releases/check/`:
   - `name`: nome amigável do módulo
   - `slug`: `module`
   - `version`: `latest_version`
   - `requires`: `min_platform_version`
   - `last_updated`: `published_at`
   - `download_link`: `download_url`
   - `sections`: `['changelog' => nl2br(esc_html($data['changelog']))]`

### 3.3. Autenticação e Validação SHA-256 no Download (`http_request_args` + `upgrader_pre_download`)

1. No filtro **`http_request_args`**, quando a URL começar com `VETTRYX_HUB_URL . '/api/v1/releases/'`, injete automaticamente o header `Authorization: Bearer <VETTRYX_LICENSE_KEY>`.
2. No filtro **`upgrader_pre_download`** (ou após `download_url()`), valide `hash_file('sha256', $tmp_file)` contra `sha256` retornado no `/check/` e contra o header `X-Package-SHA256`; caso divirja, apague `$tmp_file` e retorne `new WP_Error('vettryx_sha256_mismatch', 'Falha na validação SHA-256 do pacote.')`.
