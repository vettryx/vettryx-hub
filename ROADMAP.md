# Roadmap — VETTRYX Hub

## Ecossistema Oficial VETTRYX Tech

O ecossistema é estruturado em uma tríade complementar:

- **VETTRYX Hub** (*Control Plane*): gestão centralizada de clientes, licenças, *feature toggles*, telemetria, releases com SHA-256, Portal do Cliente e temas White-Label.
- **VETTRYX WP Core** (*WordPress*): núcleo de plugins WordPress acoplado ao Hub via API v1 (licenciamento, heartbeat, telemetria e auto-update em 1 clique).
- **VETTRYX OS** (*Plataforma Python/Django*): plataforma modular SaaS em Python/Django (a partir da RN Pinturas) acoplada ao Hub via `VettryxHubClient`.

## Política de Versionamento (SemVer)

Este projeto adota **Versionamento Semântico (SemVer)** com disciplina estrita de pré-lançamento:

- Toda a fase de construção, refatoração, endurecimento do core e validação ocorre na série **`0.x.y`**.
- A versão **`v1.0.0`** só será marcada quando todos os módulos core, instalador gráfico, motor de temas, auto-update e suíte de testes estiverem validados em produção.

---

## Milestones

- [x] v1.5.6 — Ajustar controles e indicadores de módulos, cards de licença, SHA-256 e mensagem de telemetria.
- [x] v1.5.5 — Alinhar os cards e as ações das listagens ao padrão do Solutions.
- [x] v1.5.4 — Reduzir a coluna de ações da lista de módulos a dois botões compactos.
- [x] v1.5.3 — Encurtar buscas e compactar ações e metadados na lista de módulos.
- [x] v1.5.2 — Remover o CSS local e alinhar indicadores, cards e cópia do SHA-256 ao UI Core.
- [x] v1.5.1 — Unificar filtros AJAX e ações das listagens e restaurar a árvore de módulos.

### `v0.1.0` — Blindagem do Core (Concluída)

- [x] Criar `ROADMAP.md` e `AGENTS.md` na branch `feat/v0.1.0-core-hardening`
- [x] Corrigir bug crítico de rotação de chave de API em `apps/licenses/admin.py` (evitar `INSERT` duplicado ao alterar PK `uuid`)
- [x] Completar validação em `apps/common/api_security.py` (bloquear licenças expiradas e clientes com `idle=True`) e refletir status real no `/api/v1/licenses/sync/`
- [x] Otimizar query N+1 em `LicenseSyncAPIView` com `select_related("platform", "module_type")`
- [x] Restringir `SFTPStorage` apenas para ambiente de produção (`DEBUG=False`), usando storage local em desenvolvimento
- [x] Remover dependência de IDs hardcoded em `ContactBase.save()` (`apps/common/models.py`)
- [x] Proteger geração incremental de `Client.uid` contra condição de corrida (`transaction.atomic` + lock)
- [x] Sincronizar `requirements.txt` com `pyproject.toml` (via Poetry) e revisar `update_packages.py`
- [x] Criar suíte inicial de testes automatizados (`apps/*/tests.py`) cobrindo autenticação M2M, sync de licenças, rotação de chave e telemetria

### `v0.2.0` — UI Moderna & White-Label (Concluída)

- [x] Estruturar layout web próprio fora do Django Admin com Tailwind CSS + HTMX + Alpine.js
- [x] Implementar motor de temas (`BrandTheme`) baseado em CSS Variables (padrão VETTRYX + personalização por cliente)
- [x] Expor CRUDs web completos para `clients`, `modules`, `licenses` e visualização de `telemetry` reutilizando `Common*View`
- [x] Implementar whitelist obrigatória no `order_by` de `CommonListView`

### `v0.3.0` — Central de Releases & Auto-Update (1 Clique) (Concluída)

- [x] Criar app `releases` para versionamento de módulos/produtos, changelog, pacotes e checksum SHA-256
- [x] Criar API autenticada por licença para verificação de updates e download seguro (suporte a plugins WordPress e instâncias Django)

### `v0.4.0` — Instalador Gráfico (Setup Wizard Zero-Terminal) (Concluída)

- [x] Criar fluxo `/setup/` com `SetupRequiredMiddleware` para instalação guiada via navegador
- [x] Permitir escolha e teste de conexão de banco (SQLite, PostgreSQL, MySQL) pela interface
- [x] Gravar configuração de instância, rodar `migrate`/`collectstatic` internamente, criar superusuário e aplicar branding inicial

### `v0.5.0` — Integração do Ecossistema (Concluída)

- [x] Validar contratos de API e auto-update com `vettryx-wp-core`
- [x] Preparar integração da RN Pinturas como primeiro produto completo acoplado à arquitetura VETTRYX

### `v0.6.0` — Segurança, 2FA, Testes E2E e Documentação (Concluída)

- [x] Ativar 2FA (`django-two-factor-auth`), revisar headers de segurança, CORS e rate limiting
- [x] Executar testes ponta a ponta de instalação limpa e atualização automática
- [x] Finalizar documentação técnica e `README.md`

### `v0.7.0` — Portal do Cliente (Concluída)

- [x] Criar app `portal` (`ClientUser`) com vínculo Usuário ↔ Cliente e papéis (`owner` / `member`)
- [x] Implementar isolamento rigoroso Staff vs. Cliente (`StaffRequiredMixin`, `PortalClientRequiredMixin`, proteção Anti-IDOR e roteamento pós-login)
- [x] Construir interface White-Label do Portal (`/portal/`) com Dashboard isolado, detalhe de licença, revelação/rotação segura de `api_key`, vitrine de expansão e gestão de acessos pelo Staff

### `v0.8.0` — Publicação Automática de Releases & Hierarquia Core/Addon (Concluída)

- [x] Implementar hierarquia `parent_core` em `apps/modules/` com validação Core vs. Addon, data migration e filtro dinâmico na UI
- [x] Implementar `core_module` e 3 travas de integridade Core/Addon em `apps/licenses/` e vitrine filtrada no `/api/v1/licenses/sync/` e Portal (`/portal/`)
- [x] Criar endpoint automático `POST /api/v1/releases/publish/` autenticado por `VETTRYX_CI_PUBLISH_TOKEN` e template pronto de GitHub Actions (`integrations/github_workflows/publish-release.yml`)
- [x] Expandir suíte de testes automatizados e atualizar documentação técnica (`README.md` e `.env.example`)

### `v0.9.0` — Motor de Paleta Dinâmica & Matriz Tonal (Estilo Office) (Concluída)

- [x] Criar motor matemático independente `apps/common/color_engine.py` com variações tonais estilo Office (cores padrão, muito claras e muito escuras) e fallbacks semânticos
- [x] Adicionar `BrandTheme.palette` (`JSONField`) com validação (1–20 cores), sincronização dos campos legados e data migration
- [x] Atualizar `/theme.css` com tokens/classes dinâmicas e expor endpoint JSON `GET /api/v1/theme/`
- [x] Refatorar `/settings/theme/` com editor flexível da paleta, matriz visual estilo Office ao vivo e zero CSS/JS inline
- [x] Adicionar suíte completa de testes automatizados para o motor de cores, endpoints e editor

### `v0.10.0` — Changelog da Plataforma & Pop-up de Novidades ("What's New") (Concluída)

- [x] Criar histórico estruturado `apps/common/changelog_data.py` (v0.1.0 a v0.10.0) e sincronizar `version = "0.10.0"` em `pyproject.toml`
- [x] Criar model `UserChangelogState`, helper `mark_version_as_seen` e migration em `apps/common/`
- [x] Implementar context processor `platform_changelog`, página `/changelog/` e endpoint `POST /changelog/ack/`
- [x] Usar os componentes de novidades e a grade de indicadores do UI Core v1.10.9 (v1.4.23)
- [x] Alinhar cabeçalho e rodapé do modal de novidades ao Solutions e remover o resumo duplicado (v1.4.21)
- [x] Adicionar badge de versão na topbar, item "Novidades" na sidebar e modal automático "Novidades da Atualização" (zero CSS/JS inline)
- [x] Adicionar testes automatizados cobrindo consistência SemVer, estado de leitura, modal e auditoria de templates

### `v0.11.0` — Chaves de Acesso (Passkeys / WebAuthn) & Recuperação Blindada de Conta (Concluída)

- [x] Instalar `webauthn` via Poetry, sincronizar `requirements.txt` e configurar variáveis WebAuthn, e-mail e quarentena em `settings.py` / `.env.example`
- [x] Criar app `security` com `WebAuthnCredential`, `SecurityRecoveryRequest`, `SecurityAuditLog` e migrations
- [x] Implementar fluxo completo de Passkeys/WebAuthn (cadastro, login passwordless/discoverable e gerenciamento em `static/js/webauthn.js`)
- [x] Implementar esquecimento de senha blindado (`/account/password/reset/`), recuperação com quarentena de 48h (`/account/recovery/`) e comando CLI `reset_user_2fa`
- [x] Atualizar telas 2FA, login e changelog (`0.11.0`) e adicionar suíte completa de testes automatizados

### `v0.12.0` — Gestão de Usuários, Ficha Cadastral Completa & Onboarding Zero-Knowledge (Concluída)

- [x] Implementar Política de Senhas Fortes (complexidade mínima de 12 caracteres), `UserSecurityState`, `PasswordHistory` e `ForcePasswordChangeMiddleware`
- [x] Criar Meu Perfil (`/account/profile/`), troca de senha autenticada (`/account/password/change/`), ativação por convite (`/account/activate/`) e Gestão de Usuários (`/users/`) com trava anti-lockout
- [x] Expandir ficha cadastral completa de `Client` (fiscal, endereço completo, representante legal, `get_document_context()`) e integração ViaCEP (`/clients/api/cep/<cep>/`)
- [x] Refatorar "Novo Acesso ao Portal" para Onboarding Zero-Knowledge (`invite_link` e `temp_password` forte de 16 caracteres)
- [x] Adicionar suíte completa de testes automatizados e atualizar changelog (`0.12.0`)

### `v0.13.0` — Perfil Completo, Endereço Inteligente Bidirecional & Ações Instantâneas (Concluída)

- [x] Corrigir carregamento inicial de `UserProfileForm` e expandir `UserSecurityState` (`avatar`, `job_title`, `phone`) com upload/remoção de foto, avatar na topbar, sessões ativas e revogação de outras sessões
- [x] Blindar `/clients/api/cep/<cep>/` com fallback automático ViaCEP → BrasilAPI e criar autocomplete bidirecional `/clients/api/address-search/` (ViaCEP + Nominatim/OSM) integrado ao formulário de clientes
- [x] Modernizar Contatos Adicionais removendo checkbox `DELETE`, implementando exclusão instantânea com modal de confirmação (`POST /clients/<id>/contacts/<id>/delete/`) e adição dinâmica (`+ Adicionar Contato`)
- [x] Adicionar suíte completa de testes automatizados e atualizar changelog (`0.13.0`)

### `v0.14.0` — Sidebar Fixa, Endereço Bidirecional Corrigido, Contatos Dinâmicos & Máscaras Automáticas (Concluída)

- [x] Fixar barra lateral esquerda no desktop (`position: sticky; top: 0; height: 100vh`) mantendo gaveta mobile em `base.html` e `portal/base_portal.html`
- [x] Corrigir busca bidirecional de endereço (ViaCEP + fallback BrasilAPI, parser Nominatim sem concatenação e enriquecimento de campos vazios via CEP, foco automático em número)
- [x] Corrigir botão `+ Adicionar Contato` via `<template data-contact-empty-form>` e delegação de eventos com remoção instantânea de linhas novas/salvas
- [x] Criar motor global de máscaras automáticas (`static/js/input-masks.js`), normalização nos formulários e template filters (`format_document`, `format_phone`, `format_cep`) nas listagens e detalhes
- [x] Adicionar suíte completa de testes automatizados e atualizar changelog (`0.14.0`)

### `v0.15.0` — Correção do Autocomplete de Endereço, Titular PF & Suporte a Clientes Internacionais (Concluída)

- [x] Corrigir definitivamente busca bidirecional de endereço (enriquecimento oficial via ViaCEP por logradouro quando Nominatim omitir CEP/bairro, bloqueio de `00000-000`, suporte a busca internacional e preenchimento confiável no front-end)
- [x] Adicionar suporte completo a clientes do exterior (`is_international`, `country`, ampliação de `state`/`cep`/`cpf_cnpj`/`legal_rep_cpf`, migration, labels/máscaras dinâmicas e badges nas listagens/detalhes)
- [x] Adicionar opção "Mesmos dados do titular (Pessoa Física)" (`legal_rep_same_as_client`) com sincronização reativa no front-end e espelhamento garantido no backend
- [x] Adicionar suíte completa de testes automatizados e atualizar changelog (`0.15.0`)

### `v0.16.0` — Correção do Autocomplete de Endereço, Remoção Instantânea de Logos & `CHANGELOG.md` (Concluída)

- [x] Migrar o histórico de versões para `CHANGELOG.md` na raiz, com parser em cache (`lru_cache`) em `apps/common/changelog_data.py` preservando o contrato do pop-up de Novidades e de `/changelog/`
- [x] Corrigir definitivamente o preenchimento de CEP, Bairro, Cidade e UF ao selecionar logradouro (backend, `input-masks.js` e handler `mousedown` no front-end), sem nunca retornar `00000-000`
- [x] Substituir "Limpar" por botão "Remover" com modal e exclusão imediata de Logo Escura, Logo Clara e Favicon em `/settings/theme/` (`POST /settings/theme/assets/<asset>/delete/`)
- [x] Adicionar suíte completa de testes automatizados

### `v0.17.0` — Inteligência de Módulos, Grafo de Dependências & Gráficos Analíticos de Uso (Concluída)

- [x] Evoluir model `Module` com `repository_url`, `depends_on`, `tech_stack`, `dependencies_health`, `metadata_synced_at`, validações de grafo, properties (`latest_release`, `outdated_libraries_count`) e migrations (schema + data)
- [x] Classificar risco SemVer e solicitar validação de bibliotecas pelo GitHub Actions (1.5.0)
- [x] Corrigir o conflito no changelog e preservar as entradas 1.5.0 e 1.4.26.
- [x] Enriquecer listagem de módulos (`/modules/`) e criar página central de Overview (`/modules/<pk>/`) com grafo de dependências, saúde das bibliotecas e linha do tempo de releases
- [x] Limitar a espera pelo GitHub na sincronização e informar falhas após redirecionamento
- [x] Vincular automaticamente pacotes de `dependencies_health` a módulos da mesma plataforma em `depends_on`
- [x] Herdar o GitHub e as releases do core para módulos internos sem repositório próprio
- [x] Automatizar sincronização de metadados no CI/CD (`ReleasePublishAPIView`, `POST /api/v1/modules/sync-metadata/`, `publish-release.yml`) e sync sob demanda via GitHub API (`POST /modules/<pk>/sync-github/`)
- [x] Criar endpoint analítico `GET /api/dashboard/metrics/` e gráficos de uso no Dashboard com Chart.js local (`static/vendor/chartjs/chart.umd.min.js`) compatíveis com Light/Dark
- [x] Adicionar suíte completa de testes automatizados

### `v0.18.0` — Adoção do `vettryx-ui-core` (`v1.0.0`) & Desduplicação da Camada de UI (Concluída)

- [x] Adicionar `vettryx-ui-core` (`v1.0.0`) às dependências, registrar `vettryx_ui_core` em `settings.py` / `urls.py` e criar data migration preservando o `BrandTheme` de produção
- [x] Refatorar `templates/base.html`, telas de autenticação (`two_factor` / `registration`) e `templates/portal/base_portal.html` para reutilizar os shells e includes do `vettryx_ui_core`
- [x] Alinhar os indicadores, as ações rápidas e as notas de atualização ao vettryx-ui-core v1.10.6.
- [x] Migrar painel, portal e perfil para o vettryx-ui-core v1.10.5 e retirar o CSS residual do Hub.
- [x] Remover CSS/JS duplicados em `static/` mantendo apenas `static/css/hub.css` e `static/js/hub-ui.js` exclusivos da Hub, alinhando `templates/clients/form.html` aos contratos da `v1.0.0`
- [x] Validar testes, auditoria de templates (zero inline), migrations e linter

### `v1.0.0` — Lançamento Oficial (Produção) (Concluída)

- [x] Congelar contratos v1 da API e publicar primeira release oficial de produção

### `v1.1.0` — Versão declarada dos módulos

- [x] Validar e auditar a versão declarada pelo CI/CD e exibi-la no catálogo com prioridade para a release própria.

### `v1.2.0` — Catálogo hierárquico

- [x] Agrupar addons por Core com filtros, contadores, dependências e controles de expansão.

### `v1.2.1` — Markdown compartilhado

- [x] Adotar os filtros e estilos de Markdown do `vettryx-ui-core` v1.1.0.

### `v1.3.0` — PWA White-Label

- [x] Atualizar o UI Core para v1.4.0 e ativar o PWA com página offline no Hub.

### `v1.3.1` — Atualização do UI Core

- [x] Atualizar o UI Core para v1.5.0 e sincronizar a versão exibida pelo Hub com o `pyproject.toml`.

### `v1.4.19` — Deploy do Hub

- [x] Disparar o deploy após a atualização automática do UI Core.

### `v1.4.0` — Painel BI personalizável

- [x] Integrar o painel BI do UI Core v1.5.0 com preferências por usuário, detalhamento e CSV.
- [x] Integrar o UI Core v1.7.1 e reconhecer as versões compactas geradas pelo CI no changelog.
