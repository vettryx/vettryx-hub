# Roadmap — VETTRYX Hub

## Política de Versionamento (SemVer)

Este projeto adota **Versionamento Semântico (SemVer)** com disciplina estrita de pré-lançamento:

- Toda a fase de construção, refatoração, endurecimento do core e validação ocorre na série **`0.x.y`**.
- A versão **`v1.0.0`** só será marcada quando todos os módulos core, instalador gráfico, motor de temas, auto-update e suíte de testes estiverem validados em produção.

---

## Milestones

### `v0.1.0` — Blindagem do Core (Em andamento)

- [x] Criar `ROADMAP.md` e `AGENTS.md` na branch `feat/v0.1.0-core-hardening`
- [ ] Corrigir bug crítico de rotação de chave de API em `apps/licenses/admin.py` (evitar `INSERT` duplicado ao alterar PK `uuid`)
- [ ] Completar validação em `apps/common/api_security.py` (bloquear licenças expiradas e clientes com `idle=True`) e refletir status real no `/api/v1/licenses/sync/`
- [ ] Otimizar query N+1 em `LicenseSyncAPIView` com `select_related("platform", "module_type")`
- [ ] Restringir `SFTPStorage` apenas para ambiente de produção (`DEBUG=False`), usando storage local em desenvolvimento
- [ ] Remover dependência de IDs hardcoded em `ContactBase.save()` (`apps/common/models.py`)
- [ ] Proteger geração incremental de `Client.uid` contra condição de corrida (`transaction.atomic` + lock)
- [ ] Sincronizar `requirements.txt` com `pyproject.toml` (via Poetry) e revisar `update_packages.py`
- [ ] Criar suíte inicial de testes automatizados (`apps/*/tests.py`) cobrindo autenticação M2M, sync de licenças, rotação de chave e telemetria

### `v0.2.0` — UI Moderna & White-Label

- [ ] Estruturar layout web próprio fora do Django Admin com Tailwind CSS + HTMX + Alpine.js
- [ ] Implementar motor de temas (`BrandTheme`) baseado em CSS Variables (padrão VETTRYX + personalização por cliente)
- [ ] Expor CRUDs web completos para `clients`, `modules`, `licenses` e visualização de `telemetry` reutilizando `Common*View`
- [ ] Implementar whitelist obrigatória no `order_by` de `CommonListView`

### `v0.3.0` — Central de Releases & Auto-Update (1 Clique)

- [ ] Criar app `releases` para versionamento de módulos/produtos, changelog, pacotes e checksum SHA-256
- [ ] Criar API autenticada por licença para verificação de updates e download seguro (suporte a plugins WordPress e instâncias Django)

### `v0.4.0` — Instalador Gráfico (Setup Wizard Zero-Terminal)

- [ ] Criar fluxo `/setup/` com `SetupRequiredMiddleware` para instalação guiada via navegador
- [ ] Permitir escolha e teste de conexão de banco (SQLite, PostgreSQL, MySQL) pela interface
- [ ] Gravar configuração de instância, rodar `migrate`/`collectstatic` internamente, criar superusuário e aplicar branding inicial

### `v0.5.0` — Integração do Ecossistema

- [ ] Validar contratos de API e auto-update com `vettryx-wp-core`
- [ ] Preparar integração da RN Pinturas como primeiro produto completo acoplado à arquitetura VETTRYX

### `v0.9.0` / `v1.0.0-rc.1` — Release Candidate (Homologação)

- [ ] Ativar 2FA (`django-two-factor-auth`), revisar headers de segurança, CORS e rate limiting
- [ ] Executar testes ponta a ponta de instalação limpa e atualização automática
- [ ] Finalizar documentação técnica e `README.md`

### `v1.0.0` — Lançamento Oficial (Produção)

- [ ] Congelar contratos v1 da API e publicar primeira release oficial de produção
