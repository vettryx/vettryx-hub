# Changelog — VETTRYX Hub

Histórico oficial da série ativa (`1.x.x`) da **VETTRYX Hub**.

## Índice Histórico

- [Série 0.x.x (Pré-lançamento: v0.1.0 a v0.18.1)](docs/changelogs/CHANGELOG-v0.md)

## [Unreleased]

- Atualiza o vettryx-ui-core para v1.7.1 e corrige a leitura das versões publicadas pelo CI.

## [1.5.6] - 2026-12-30

- Espaça os controles de expansão dos módulos e padroniza o valor do indicador de bibliotecas desatualizadas.
- Uniformiza a altura dos cards de módulos da licença, alinha o SHA-256 ao botão Copiar e destaca a mensagem de telemetria.

## [1.5.5] - 2026-12-30

- Reúne cabeçalho, filtros e tabela das seis listagens em um único card e exibe ações compactas com ícone e texto na mesma linha.

## [1.5.4] - 2026-12-30

- Mantém Detalhes e Editar na lista de módulos e transfere Inativar, Reativar e Excluir para a página de detalhes.

## [1.5.3] - 2026-12-30

- Encurta os textos de busca de clientes e releases, compacta as ações de módulos e posiciona o selo Core Base ao lado do nome.

## [1.5.2] - 2026-12-30

- Remove o CSS local das listagens e usa as grades e ações do UI Core no detalhe de módulos.

## [1.5.1] - 2026-12-30

- Padroniza filtros, ações e buscas AJAX nas seis listagens administrativas com o UI Core.
- Restaura o recuo dos módulos filhos na árvore de módulos.

## [1.5.0] - 2026-12-29

- Exibe o risco SemVer das atualizações na auditoria de bibliotecas.
- Permite à equipe solicitar validação pelo workflow manual safe-update.yml na branch
  main do módulo. O repositório deve fornecer esse workflow sem publicação e o
  GITHUB_TOKEN precisa de permissão de escrita em Actions. Sem token, apenas
  registra a intenção no histórico do módulo.

## [1.4.26] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.12.

## [1.4.25] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.11.

## [1.4.24] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.10.

## [1.4.23] - 2026-12-29 — Novidades e indicadores

> O painel e o histórico de versões adotam os componentes do UI Core v1.10.9.

### Melhoria

- Alinha o botão de fechar e as ações do modal de novidades, destaca a versão atual no histórico e organiza os indicadores do painel na grade do UI Core.

## [1.4.22] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.9.

## [1.4.21] - 2026-12-29 — Novidades da atualização

> O modal de novidades segue o padrão visual do VETTRYX Solutions.

### Correção

- Mantém o botão de fechar ao lado do título, alinha as ações à direita e remove o resumo repetido no modal de novidades.

## [1.4.20] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.7.

## [1.4.19] - 2026-12-29

- Dispara o deploy de produção após a atualização automática do UI Core.

## [1.4.18] - 2026-12-29

- Uniformiza os indicadores e as ações rápidas do dashboard com o vettryx-ui-core v1.10.6.
- Aproxima a categoria do texto de cada nota e destaca a versão atual no histórico.

## [1.4.17] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.6.

## [1.4.16] - 2026-12-29

- Remove a folha de estilos e o Tailwind do Hub. O painel, o portal e o perfil passam a usar os componentes do vettryx-ui-core v1.10.5.

## [1.4.15] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.5.

## [1.4.14] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.4.

## [1.4.13] - 2026-12-29

- Atualiza vettryx-ui-core para v1.10.3.

## [1.4.12] - 2026-12-28

- Atualiza vettryx-ui-core para v1.10.2.

## [1.4.11] - 2026-12-27

- Atualiza vettryx-ui-core para v1.10.1.

## [1.4.10] - 2026-12-26

- Atualiza vettryx-ui-core para v1.10.0.

## [1.4.9] - 2026-12-23

- Atualiza vettryx-ui-core para v1.9.2.

## [1.4.8] - 2026-12-23

- Atualiza vettryx-ui-core para v1.9.1.

## [1.4.7] - 2026-12-23

- Atualiza vettryx-ui-core para v1.9.0.

## [1.4.6] - 2026-12-23

- Atualiza vettryx-ui-core para v1.8.2.

## [1.4.5] - 2026-12-23

- Atualiza vettryx-ui-core para v1.8.3.

## [1.4.4] - 2026-12-22

- Atualiza vettryx-ui-core para v1.8.0.

## [1.4.3] - 2026-12-21

- Atualiza vettryx-ui-core para v1.6.2.

## [1.4.2] - 2026-12-18 — Atualização do vettryx-ui-core

> O Hub passa a usar a versão 1.6.0 da biblioteca de interface.

### Melhoria

- Atualiza vettryx-ui-core para v1.6.0.

## [1.4.1] - 2026-12-18 — Atualização do vettryx-ui-core

> O Hub passa a usar a versão 1.5.1 da biblioteca de interface.

### Melhoria

- Atualiza vettryx-ui-core para v1.5.1.

## [1.4.0] - 2026-12-17 — Painel BI personalizável

> Cada usuário da equipe pode organizar seus gráficos e exportar os dados de um segmento.

### Novidade

- Integrado o painel BI do UI Core v1.5.0 com seis indicadores, detalhamento e exportação CSV.
- Adicionadas preferências individuais de visibilidade, ordem, gráfico, período e largura.

## [1.3.1] - 2026-12-17 — Atualização do UI Core

> O Hub passa a usar a versão 1.5.0 da biblioteca de interface.

### Melhoria

- Atualiza vettryx-ui-core para v1.5.0.

## [1.3.0] - 2026-12-17 — PWA com identidade visual do cliente

> O Hub pode ser instalado como aplicativo e oferece uma página de aviso quando a conexão cai.

### Novidade

- Ativados o manifesto e o suporte offline do `vettryx-ui-core` v1.4.0 com cache próprio do Hub.

## [1.2.1] - 2026-12-17 — Markdown compartilhado

> O Hub usa os filtros e estilos do VETTRYX UI Core v1.1.0 nas notas de versão e no histórico de novidades.

### Melhoria

- Removidos os filtros e estilos locais de Markdown duplicados.

## [1.2.0] - 2026-12-17 — Hierarquia no catálogo de módulos

> A busca por um addon agora mostra também o Core ao qual ele pertence.

### Novidade

- O catálogo agrupa os módulos por Core, mostra dependências e permite expandir ou recolher os grupos.
- Os filtros mantêm o Core dos resultados e mostram quantos filhos correspondem à seleção.

## [1.1.0] - 2026-12-17 — Versão declarada dos módulos

> Módulos distribuídos pelo Core agora podem informar sua própria versão sem publicar uma release separada.

### Novidade

- O CI/CD pode informar `declared_version` em `POST /api/v1/modules/sync-metadata/`. O Hub valida SemVer e registra as mudanças no histórico. Omissão ou `null` preserva o valor e texto vazio o remove.
- O catálogo mostra a versão declarada na ausência de release própria e indica a versão publicada do Core pai quando disponível. O campo também aparece no detalhe, no formulário e no Admin.

## [1.0.3] - 2026-12-16 — Importação de Tags Históricas do GitHub, Resiliência de Persistência & Backfill de Eventos

> Corrige a importação de tags Git históricas sem release formal no GitHub, blinda a persistência contra falhas de storage e popula o `Histórico do Módulo` para módulos e releases pré-existentes.

### Correção

- Incluída paginação de `/repos/{owner}/{repo}/tags?per_page=100` em `sync_module_from_github` para importar tags SemVer antigas (`v0.1.0` em diante) mesmo quando não possuem objeto Release formal no GitHub.
- Adicionado tratamento seguro de falhas de armazenamento (`_attach_package_safely`) e isolamento por release para garantir que todas as versões históricas sejam gravadas com valores válidos mesmo sem pacote `.zip`.
- Garantido registro automático de eventos `ModuleAuditEvent` tanto no sucesso quanto em falhas de conexão/API da sincronização com o GitHub.

### Melhoria

- Adicionada data migration idempotente (`0007_populate_module_audit_events`) populando eventos iniciais (`created`, `github_sync`, `metadata_sync`, `release_published`) para módulos e releases já existentes no banco.

## [1.0.2] - 2026-12-16 — Histórico Completo do Módulo, Sincronização Integral de Releases & Herança para Addons

> Garante a importação integral de todas as releases históricas do GitHub (inclusive em repositórios privados ou sem asset `.zip`), propaga sincronização e exibe releases herdadas em módulos Addon Filho, e introduz a linha do tempo de auditoria `Histórico do Módulo`.

### Novidade

- Novo modelo `ModuleAuditEvent` com registro automático de criação/edição de módulos, sincronizações com o GitHub, auditorias via CI/CD (`sync-metadata`) e publicações de releases, exibido na nova aba `Histórico do Módulo` em `/modules/<pk>/`.
- Propagação da sincronização GitHub do Core para Addons Filho com `repository_url` própria e exibição de releases herdadas do Core Pai com badge `Via <Core Pai>` em addons sem repositório próprio.

### Correção

- Corrigido o download de assets em repositórios privados do GitHub utilizando a URL da API do asset com `Accept: application/octet-stream` e fallback para `zipball_url` seguindo redirecionamentos, preservando o registro histórico da `Release` mesmo quando o download do pacote falhar.

## [1.0.1] - 2026-12-16 — Histórico Completo de Releases do GitHub, Release Notes em HTML & Governança Markdown

> Renderiza release notes Markdown em HTML sanitizado na Hub, importa todo o histórico paginado de releases do GitHub, rotaciona o changelog por série major e implanta validação automática com `markdownlint`.

### Novidade

- Template filters seguros `render_release_notes` e `render_release_inline` (`apps/releases/templatetags/release_extras.py`) convertendo Markdown básico (`###`, `####`, listas `-`/`*`, citações `>`, `**negrito**`, `` `código` `` e links `https://`) em HTML limpo sem CSS inline e com proteção contra XSS.
- Sincronização histórica paginada em `sync_module_from_github` (`GET /repos/{owner}/{repo}/releases?per_page=100` seguindo `Link: rel="next"`), importando releases e pré-releases com `published_at` original, atualização idempotente de notas e cálculo real de `SHA-256`.

### Melhoria

- Rotação escalável do `CHANGELOG.md` movendo a série congelada `0.x.x` para `docs/changelogs/CHANGELOG-v0.md`, com leitura unificada no parser da plataforma e regra documentada em `AGENTS.md`.
- Implantação de `.markdownlint.json`, `.markdownlintignore`, revisão completa de todos os arquivos `.md` e verificação automática via `markdownlint-cli2` no workflow do GitHub Actions.

## [1.0.0] - 2026-12-16 — Lançamento Oficial em Produção

> Consolidação oficial da VETTRYX Hub em produção como Control Plane central para gestão de clientes, licenças, releases automatizadas, telemetria e identidade visual White-Label.

### Novidade

- Estabilização oficial da série `1.0.0` em ambiente de produção (`stable`), encerrando o ciclo de pré-lançamento (`0.x.x`).

### Melhoria

- Unificação completa da personalização visual com paleta dinâmica, contraste automático WCAG 2.2 AA e preview em tempo real.
- Fluxo ponta a ponta validado para licenciamento multi-sistema, publicação automática de releases com verificação SHA-256, Portal do Cliente e onboarding seguro.
