# AGENTS.md — Regras de Engenharia do VETTRYX Hub

Siga a governança central de [vettryx/.github/AGENTS.md](https://github.com/vettryx/.github/blob/main/AGENTS.md). As regras abaixo complementam essa governança no `vettryx-hub`.

---

## 1. Stack e Gerenciamento de Ambiente

- O `pyproject.toml` define Python `>=3.14,<4.0`, Django `>=6.0,<7.0` e o alvo `py314` do Ruff. O projeto também usa Django REST Framework.
- **Gerenciador de dependências:** **Poetry** (`pyproject.toml` é a única fonte da verdade).
  - **Nunca** utilizar `pip freeze` global para gerar ou atualizar `requirements.txt`.
  - Exporte `requirements.txt` com `poetry export -f requirements.txt -o requirements.txt`.
  - Nunca crie ou mantenha uma `.venv` em pastas sincronizadas. Configure o Poetry para usar um diretório fora da sincronização.
- **Organização de aplicativos:** todos os apps locais residem em `apps/` (adicionado ao `sys.path` em `vettryx_hub/settings.py`) e devem ser registrados e importados **sem** o prefixo `apps.` (ex.: `from common.models import IdleBase`).

---

## 2. Fluxo de Git e Versionamento

- **Proteção da `main`:** nunca commitar diretamente na branch `main`. Trabalhar sempre em branches dedicadas (`feat/...`, `fix/...`, `docs/...`, `refactor/...`).
- **Padrão de commits:** utilizar **Conventional Commits** com mensagens escritas em **Português do Brasil (pt-BR)** — ex.: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`.
- **Rastreabilidade de entregas:** consultar e atualizar os checkboxes do `ROADMAP.md` a cada entrega concluída.
- **Política de versão:** seguir SemVer (`0.x.y` durante a evolução até a estabilização completa para `v1.0.0`).
- A rotação do `CHANGELOG.md` é obrigatória por versão major. Mantenha na raiz apenas `[Unreleased]`, os links do índice e a série ativa. Ao encerrar uma série ou iniciar outra, mova o histórico completo da série encerrada para `docs/changelogs/CHANGELOG-v*.md`, substituindo `*` pelo número da major (por exemplo, `docs/changelogs/CHANGELOG-v0.md`).

---

## 3. Padrões de Código e Arquitetura

- **Separação por domínio:** manter fronteiras claras entre os apps (`common`, `clients`, `modules`, `licenses`, `telemetry` e futuros apps como `releases`).
- **Soft Delete e herança de modelos:** reutilizar `NoteBase` e `IdleBase` para entidades que suportam inativação lógica (`idle=True`), exceto registros imutáveis de auditoria/log (como `TelemetryLog`).
- **Proibição de IDs hardcoded:** nunca utilizar IDs numéricos fixos de tabelas auxiliares/domínio em regras de negócio (ex.: preferir slugs, códigos semânticos ou enums).
- **White-Label e Design Tokens:** toda interface web construída fora do Django Admin deve utilizar **Design Tokens via CSS Variables** (sem cores hardcoded), garantindo compatibilidade total com temas por cliente (`BrandTheme`).
- Os templates HTML devem passar em `ThemeCSSAndTemplateAuditTests`. São proibidos blocos `<style>`, scripts `<script>` com código inline e atributos de CSS ou JavaScript inline, como `style` e `onclick`.
  - Mantenha CSS em `static/css/` e JavaScript em `static/js/`. Carregue os arquivos por `templates/css_includes.html` e `templates/js_includes.html`. Sirva os tokens dinâmicos de `BrandTheme` em `/theme.css`.

---

## 4. Segurança e Qualidade Obrigatória

- **Proteção de segredos:** nunca expor, logar, imprimir ou commitar valores reais de `.env`, senhas, chaves secretas, tokens ou credenciais de infraestrutura.
- É proibido mencionar em qualquer arquivo a sigla formada pelas letras `P`, `C` e `I`, nessa ordem, sem separadores.
- **Checklist obrigatório antes de finalizar qualquer alteração de código** (executado via Poetry):
  1. Linter e formatação: `poetry run ruff check .` / `poetry run task lint`
  2. Verificação de integridade do Django: `poetry run python manage.py check`
  3. Suíte de testes automatizados: `poetry run python manage.py test`
- Toda nova funcionalidade ou correção exige testes automatizados de sucesso e de falha. Antes de cada commit, execute esses testes e confirme que todos passaram.
