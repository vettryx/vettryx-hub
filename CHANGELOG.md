# Changelog — VETTRYX Hub

Histórico oficial da série ativa (`1.x.x`) da **VETTRYX Hub**.

## Índice Histórico

- [Série 0.x.x (Pré-lançamento: v0.1.0 a v0.18.1)](docs/changelogs/CHANGELOG-v0.md)

## [Unreleased]

Nenhuma alteração pendente de publicação.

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
