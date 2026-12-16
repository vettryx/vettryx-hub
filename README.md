# VETTRYX Hub

Painel central (*Control Plane*) e API RESTful de gestão SaaS da **VETTRYX Tech** para licenciamento de sistemas, *feature toggles* por cliente, central de releases com auto-update validado por SHA-256, telemetria remota, Portal do Cliente multi-tenant, interface web White-Label e instalador gráfico Zero-Terminal.

## Tríade do Ecossistema VETTRYX

- **VETTRYX Hub** (*Control Plane*): painel administrativo, API M2M v1, Central de Releases, Portal do Cliente (`/portal/`) e motor White-Label.
- **VETTRYX WP Core** (*WordPress*): ecossistema de plugins WordPress integrado via contrato v1 (`integrations/wp_core_contract.md`).
- **VETTRYX OS** (*Plataforma Python/Django*): produtos e ERPs SaaS em Python/Django (como RN Pinturas) integrados via `VettryxHubClient` (`integrations/django_client/`).

---

## Arquitetura de Domínios

Todos os aplicativos locais residem em `apps/` (adicionado ao `sys.path` em `vettryx_hub/settings.py`) e são importados sem o prefixo `apps.`:

| App | Responsabilidade |
| :--- | :--- |
| **`common`** | Mixins (`NoteBase`, `IdleBase`, `ContactBase`), tabelas auxiliares, motor White-Label (`BrandTheme` + `/theme.css`), segurança M2M (`BearerLicenseAuthentication`), throttling (`LicenseRateThrottle`), Dashboard e CBVs genéricas com whitelist de ordenação |
| **`clients`** | Cadastro de clientes com `uid` sequencial protegido contra concorrência, normalização de documentos e contatos |
| **`modules`** | Catálogo hierárquico de módulos/plugins (`parent_core`: Core Base → Addons da mesma plataforma) |
| **`licenses`** | Licenças vinculadas ao `core_module` com travas anti-mistura Core/Addon, `api_key` rotacionável (sem alterar PK `uuid`), permissões N:N (`LicenseModulePermission`), rastreamento de saúde (`Heartbeat`) e guia "Conectar Aplicação" |
| **`releases`** | Central de releases SemVer 2.0, publicação automática via CI/CD (`/api/v1/releases/publish/`), upload de pacotes (`.zip`, `.tar.gz`, `.tgz`), checksum SHA-256 automático, streaming autenticado e auditoria imutável (`ReleaseDownloadLog`) |
| **`telemetry`** | Ingestão e visualização somente leitura de eventos/erros remotos com inspeção de payload JSON |
| **`installer`** | Setup Wizard gráfico Zero-Terminal (`/setup/`) com `SetupRequiredMiddleware` e persistência atômica em `config/instance.json` |
| **`portal`** | Portal do Cliente multi-tenant (`/portal/`) com vínculo `ClientUser` (`owner`/`member`), isolamento Anti-IDOR, `api_key` mascarada, vitrine de expansão e gestão de acessos pelo Staff |

---

## Stack e Requisitos

- **Runtime:** Python `>=3.14`
- **Back-end:** Django `>=6.0`, Django REST Framework, Poetry (`pyproject.toml` como fonte única da verdade)
- **Segurança:** `django-two-factor-auth` (TOTP + Backup Tokens), `django-axes` (anti-força bruta), `django-cors-headers`, headers de segurança e rate limiting por `api_key`
- **Front-end (Zero-Build & White-Label):** Django Templates + Tailwind CSS + HTMX + Alpine.js, **zero `<style>`/`<script>`/handlers inline** (estáticos em `static/css/`, `static/js/` e tokens dinâmicos em `/theme.css`)
- **Bancos suportados:** SQLite, PostgreSQL (`psycopg[binary]`) e MySQL/MariaDB (`mysqlclient`)

---

## Execução Local & Setup Wizard (`/setup/`)

### 1. Instalar dependências via Poetry

```bash
poetry install
```

### 2. Iniciar o servidor (Modo Zero-Terminal)

Em uma instância limpa (sem `config/instance.json` e sem superusuário pré-existente):

```bash
poetry run python manage.py runserver
```

Acesse `http://127.0.0.1:8000/` no navegador. Você será redirecionado automaticamente para **`/setup/`**, onde poderá:

1. Validar requisitos do ambiente e drivers de banco;
2. Escolher SQLite, PostgreSQL ou MySQL e testar a conexão em tempo real;
3. Definir nome da marca, `ALLOWED_HOSTS` e paleta de cores White-Label;
4. Criar a conta administradora (o instalador aplica `migrate`, grava `config/instance.json` com `SECRET_KEY` segura e bloqueia `/setup/` automaticamente).

> **Modo tradicional via `.env`:** se preferir configurar manualmente, copie `.env.example` para `.env`, preencha as variáveis e execute `poetry run python manage.py migrate` + `poetry run python manage.py createsuperuser`.

---

## Deploy e Atualização em Produção (Debian + Gunicorn + systemd)

1. Instale dependências de produção a partir do Poetry (ou `requirements.txt` sincronizado via Poetry):

   ```bash
   poetry install --only main
   ```

2. Configure `.env` (ou conclua o `/setup/` via navegador) com `DEBUG=False`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `USE_PROXY_SSL_HEADER=True` (atrás de Nginx/Caddy) e credenciais SFTP (se usar mídia remota).
3. Colete os arquivos estáticos (servidos via WhiteNoise com `CompressedManifestStaticFilesStorage`) e aplique migrations:

   ```bash
   poetry run python manage.py migrate --noinput
   poetry run python manage.py collectstatic --noinput
   ```

4. Execute o servidor WSGI via Gunicorn (gerenciado por `systemd`):

   ```bash
   poetry run gunicorn vettryx_hub.wsgi:application --bind 127.0.0.1:8000 --workers 3
   ```

---

## API RESTful v1 (Autenticação M2M)

Todos os endpoints `/api/v1/...` exigem o cabeçalho `Authorization: Bearer <api_key>`, respeitam CORS restrito a `CORS_ALLOWED_ORIGINS` (`^/api/.*$`) e possuem rate limiting por licença (`X-Package-SHA256` nos downloads).

| Endpoint | Método | Escopo Throttle (padrão) | Finalidade |
| :--- | :--- | :--- | :--- |
| `/api/v1/licenses/sync/` | `GET` | `license_api` (`120/min`) | Valida licença, atualiza `last_seen_at`, retorna cliente e módulos habilitados/disponíveis |
| `/api/v1/licenses/heartbeat/` | `POST` | `license_api` (`120/min`) | Atualiza sinal de vida (`last_seen_at`), versão instalada, plataforma e ambiente |
| `/api/v1/telemetry/logs/` | `POST` | `telemetry_api` (`300/min`) | Registra logs/erros remotos (`INFO`, `WARN`, `ERR`, `AUDIT`) com payload JSON |
| `/api/v1/releases/check/` | `GET` | `releases_api` (`60/min`) | Verifica atualização disponível (SemVer 2.0) para módulo autorizado na licença |
| `/api/v1/releases/<id>/download/` | `GET` | `releases_api` (`60/min`) | Streaming autenticado do pacote com header `X-Package-SHA256` e log de auditoria |
| `/api/v1/releases/publish/` | `POST` | `releases_publish` (`30/min`) | Publicação automática CI/CD via `VETTRYX_CI_PUBLISH_TOKEN` (`multipart/form-data`, SHA-256 automático e suporte a `overwrite=true`) |

### Conectores, Contratos e Automação CI/CD

- **Produtos Django (ex.: RN Pinturas):** utilize o cliente Python oficial em [`integrations/django_client/vettryx_client.py`](integrations/django_client/vettryx_client.py) (`VettryxHubClient`).
- **WordPress (`vettryx-wp-core`):** consulte a especificação formal em [`integrations/wp_core_contract.md`](integrations/wp_core_contract.md).
- **Publicação Automática de Releases (GitHub Actions):** copie o template pronto [`integrations/github_workflows/publish-release.yml`](integrations/github_workflows/publish-release.yml) para `.github/workflows/publish-release.yml` em qualquer plugin WordPress ou módulo VETTRYX OS e configure os secrets `VETTRYX_HUB_URL` e `VETTRYX_CI_PUBLISH_TOKEN` no repositório. Ao enviar uma tag SemVer (`git tag v1.2.0 && git push origin v1.2.0`), o pacote `.zip` limpo, changelog e requisitos mínimos são publicados automaticamente na Central de Releases.

---

## Comandos Oficiais de Qualidade

Antes de finalizar qualquer alteração (conforme [`AGENTS.md`](AGENTS.md)), execute via Poetry:

```bash
poetry run ruff check .
poetry run python manage.py makemigrations --check --dry-run
poetry run python manage.py check
poetry run python manage.py test
```
