# AGENTS.md — Regras de Engenharia do VETTRYX Hub

Este documento define as regras permanentes de engenharia, governança e qualidade para agentes de IA e desenvolvedores atuando neste repositório.

---

## 1. Stack e Gerenciamento de Ambiente

- **Stack oficial:** Python `>=3.14`, Django `>=6.0` e Django REST Framework.
- **Gerenciador de dependências:** **Poetry** (`pyproject.toml` é a única fonte da verdade).
  - **Nunca** utilizar `pip freeze` global para gerar ou atualizar `requirements.txt`.
  - Sempre exportar ou sincronizar dependências a partir do ambiente gerenciado pelo Poetry.
- **Organização de aplicativos:** todos os apps locais residem em `apps/` (adicionado ao `sys.path` em `vettryx_hub/settings.py`) e devem ser registrados e importados **sem** o prefixo `apps.` (ex.: `from common.models import IdleBase`).

---

## 2. Fluxo de Git e Versionamento

- **Proteção da `main`:** nunca commitar diretamente na branch `main`. Trabalhar sempre em branches dedicadas (`feat/...`, `fix/...`, `docs/...`, `refactor/...`).
- **Padrão de commits:** utilizar **Conventional Commits** com mensagens escritas em **Português do Brasil (pt-BR)** — ex.: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`.
- **Rastreabilidade de entregas:** consultar e atualizar os checkboxes do `ROADMAP.md` a cada entrega concluída.
- **Política de versão:** seguir SemVer (`0.x.y` durante a evolução até a estabilização completa para `v1.0.0`).
- **Rotação de Changelog:** o `CHANGELOG.md` na raiz mantém apenas a seção `[Unreleased]`, links rápidos de índice e a série major ativa (`1.x.x`). Ao iniciar uma nova série major ou congelar uma anterior, mover o histórico completo da série encerrada para `docs/changelogs/CHANGELOG-v<major>.md` (ex.: `docs/changelogs/CHANGELOG-v0.md`).

---

## 3. Padrões de Código e Arquitetura

- **Separação por domínio:** manter fronteiras claras entre os apps (`common`, `clients`, `modules`, `licenses`, `telemetry` e futuros apps como `releases`).
- **Soft Delete e herança de modelos:** reutilizar `NoteBase` e `IdleBase` para entidades que suportam inativação lógica (`idle=True`), exceto registros imutáveis de auditoria/log (como `TelemetryLog`).
- **Proibição de IDs hardcoded:** nunca utilizar IDs numéricos fixos de tabelas auxiliares/domínio em regras de negócio (ex.: preferir slugs, códigos semânticos ou enums).
- **White-Label e Design Tokens:** toda interface web construída fora do Django Admin deve utilizar **Design Tokens via CSS Variables** (sem cores hardcoded), garantindo compatibilidade total com temas por cliente (`BrandTheme`).
- **Front-end limpo:** proibido usar blocos `<style>` ou `<script>` inline em templates HTML; todo CSS/JS deve ficar em `static/css/` e `static/js/`, carregado via `templates/css_includes.html` e `templates/js_includes.html` (tokens dinâmicos do `BrandTheme` servidos via `/theme.css`).

---

## 4. Segurança e Qualidade Obrigatória

- **Proteção de segredos:** nunca expor, logar, imprimir ou commitar valores reais de `.env`, senhas, chaves secretas, tokens ou credenciais de infraestrutura.
- **Checklist obrigatório antes de finalizar qualquer alteração de código** (executado via Poetry):
  1. Linter e formatação: `poetry run ruff check .` / `poetry run task lint`
  2. Verificação de integridade do Django: `poetry run python manage.py check`
  3. Suíte de testes automatizados: `poetry run python manage.py test`
- **Cobertura de testes:** toda correção de bug ou nova funcionalidade deve incluir testes automatizados correspondentes cobrindo casos de sucesso e falha.
