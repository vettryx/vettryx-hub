# Changelog — VETTRYX Hub

## [1.0.0] - 2026-12-16 — Lançamento Oficial em Produção
> Consolidação oficial da VETTRYX Hub em produção como Control Plane central para gestão de clientes, licenças, releases automatizadas, telemetria e identidade visual White-Label.

### Novidade
- Estabilização oficial da série `1.0.0` em ambiente de produção (`stable`), encerrando o ciclo de pré-lançamento (`0.x.x`).

### Melhoria
- Unificação completa da personalização visual com paleta dinâmica, contraste automático WCAG 2.2 AA e preview em tempo real.
- Fluxo ponta a ponta validado para licenciamento multi-sistema, publicação automática de releases com verificação SHA-256, Portal do Cliente e onboarding seguro.

## [0.18.1] - 2026-12-16 — Shell Unificado em Personalização, Contraste Automático & Gráficos Dinâmicos
> Atualiza o `vettryx-ui-core` para `v1.0.1`, integra `/settings/theme/` ao shell completo da VETTRYX Hub (`VETTRYX_UI_BASE_TEMPLATE = "base.html"`), garante contraste automático em botões de ação e conecta os gráficos do Dashboard aos tokens CSS do tema ativo.

### Correção
- Configurado `VETTRYX_UI_BASE_TEMPLATE = "base.html"` para que `/settings/theme/` renderize dentro da sidebar e topbar oficiais da VETTRYX Hub (com badge de versão, Admin, avatar, Sair, Segurança 2FA e Novidades).
- Corrigido o contraste de texto em botões e badges com fundo `--brand-accent` e `--brand-secondary` utilizando `var(--brand-accent-fg)` e `var(--brand-secondary-fg)` (ex.: `+ Novo Cliente`).
- Removidas sobrescritas de cores fixas em `static/css/hub.css` e conectados os gráficos do Dashboard (`Chart.js`) à leitura dinâmica de `--brand-primary`, `--brand-accent` e `--brand-secondary`.

### Melhoria
- Atualizada dependência oficial `vettryx-ui-core` para `v1.0.1`.

## [0.18.0] - 2026-12-16 — Adoção do `vettryx-ui-core` (`v1.0.0`) & Desduplicação da Camada de UI
> Substitui a camada de UI e o motor White-Label duplicados pelo pacote oficial `vettryx-ui-core` (`v1.0.0`), preservando todos os fluxos de negócio, Passkeys/2FA e a identidade visual de produção.

### Melhoria
- Integrado o pacote oficial `vettryx-ui-core` (`v1.0.0`) para servir `/theme.css`, `/settings/theme/`, `/api/v1/theme/`, shells `vettryx_ui/base.html` e `vettryx_ui/auth_base.html`, máscaras automáticas e autocomplete de endereço.
- Adicionada data migration em `common` migrando o registro ativo de `common.BrandTheme` (nome, paleta, modo e logos/favicon) para `vettryx_ui_core.BrandTheme` sem perda em produção.
- Removidos CSS/JS duplicados de `static/`, mantendo apenas `static/css/hub.css` e `static/js/hub-ui.js` com recursos exclusivos da VETTRYX Hub.

## [0.17.0] - 2026-12-15 — Inteligência de Módulos, Grafo de Dependências & Gráficos Analíticos de Uso
> Transforma o catálogo de módulos em uma central de inteligência técnica (repositório Git, grafo de dependências, auditoria de bibliotecas e timeline de releases), automatiza a sincronização via CI/CD e GitHub API, e adiciona gráficos analíticos de uso no Dashboard.

### Novidade
- Novo Overview do Módulo (`/modules/<pk>/`) com visão geral, grafo bidirecional de dependências (`Depende de` / `Dependentes`), auditoria de stack e bibliotecas (`Atualizada` vs `Desatualizada`) e linha do tempo completa de releases com hash SHA-256 copiável.
- Novo endpoint `POST /api/v1/modules/sync-metadata/` (CI/CD) e sincronização sob demanda com a API do GitHub (`POST /modules/<pk>/sync-github/`).
- Dashboard analítico com 4 gráficos interativos (Adoção por Módulo, Módulos por Plataforma & Core, Saúde de Versões da Frota e Downloads nos Últimos 30 dias) alimentados por `GET /api/dashboard/metrics/` e Chart.js local compatível com Light/Dark.

### Melhoria
- Listagem de Módulos (`/modules/`) enriquecida com colunas Última Versão, Repositório, Saúde das Bibliotecas e acesso direto aos Detalhes.
- `ReleasePublishAPIView` (`POST /api/v1/releases/publish/`) e o template `publish-release.yml` agora coletam e sincronizam `repository_url`, `tech_stack` e `dependencies_health` automaticamente em cada release.

## [0.16.0] - 2026-12-15 — Correção do Autocomplete de Endereço, Remoção Instantânea de Logos & CHANGELOG.md
> Corrige o preenchimento completo de endereço ao buscar por logradouro, adiciona remoção instantânea com modal nas imagens de Personalização e migra o histórico de releases para `CHANGELOG.md`.

### Correção
- Corrige o preenchimento de CEP, Bairro, Cidade e UF ao selecionar um logradouro no cadastro de clientes, eliminando qualquer CEP zerado (`00000-000`).

### Melhoria
- Substitui a caixa "Limpar" de Logo Escura, Logo Clara e Favicon por botão "Remover" com modal de confirmação e exclusão imediata.
- Migra o registro de versões da plataforma para `CHANGELOG.md` na raiz do projeto com parser automático em cache.

## [0.15.0] - 2026-12-15 — Correção do Autocomplete de Endereço, Titular PF & Suporte a Clientes Internacionais
> Corrige definitivamente o preenchimento do autocomplete de endereço com enriquecimento oficial de CEP/bairro via ViaCEP, adiciona suporte completo a clientes do exterior (Tax ID, Postal Code, País e estados internacionais) e inclui sincronização automática de Representante Legal para Pessoa Física.

### Correção
- Autocomplete de endereço corrigido: resultados do Nominatim no Brasil sem CEP ou bairro agora são enriquecidos automaticamente via ViaCEP por logradouro, eliminando valores inválidos como 00000-000 e preenchendo todos os campos de endereço com confiabilidade.

### Novidade
- Suporte completo a Clientes do Exterior (is_international + country): adaptação automática de rótulos e máscaras (Tax ID / EIN / NIF / VAT, Postal Code / ZIP, Estado/Província livre, telefone internacional, ocultação de campos fiscais BR e busca de endereço global).
- Checkbox 'Mesmos dados de Dados Cadastrais & Fiscais (Pessoa Física)' no Representante Legal, espelhando automaticamente nome, CPF, e-mail e telefone do titular PF no front-end e no backend.

### Melhoria
- Badge 'Exterior' + País na listagem e nos detalhes de clientes, preservando documentos internacionais sem aplicar pontuação brasileira.

## [0.14.0] - 2026-12-15 — Sidebar Fixa, Endereço Bidirecional Corrigido, Contatos Dinâmicos & Máscaras Automáticas
> Fixa a barra lateral esquerda em telas desktop, aprimora o parser e preenchimento bidirecional de endereço, corrige a adição dinâmica de contatos adicionais e introduz um motor global de máscaras automáticas e formatação visual em todo o Hub.

### Melhoria
- Sidebar esquerda fixa no desktop (position: sticky com rolagem própria) enquanto apenas a área principal rola verticalmente, mantendo o drawer deslizante no mobile.

### Correção
- Busca bidirecional de endereço aprimorada: CEP com sanitização e fallback ViaCEP/BrasilAPI, autocomplete por logradouro separando rua, bairro, cidade, UF e CEP com complemento automático e foco direto no campo Número.
- Botão '+ Adicionar Contato' corrigido com delegação de eventos e template oculto (data-contact-empty-form), permitindo adicionar múltiplas linhas e remover linhas novas imediatamente.

### Novidade
- Motor global de máscaras automáticas (CPF, CNPJ dinâmico, telefones nacionais/internacionais, CEP, UF e máscara adaptativa por Tipo nos Contatos Adicionais) + formatação visual de documentos, telefones e CEPs nas listagens e detalhes.

## [0.13.0] - 2026-12-15 — Perfil Completo, Endereço Inteligente Bidirecional & Ações Instantâneas
> Evolui a tela Meu Perfil com foto de avatar, dados profissionais e gestão de sessões ativas, introduz busca bidirecional inteligente de endereço (CEP e logradouro com fallback automático) e moderniza os Contatos Adicionais com adição dinâmica e remoção instantânea via modal.

### Novidade
- Meu Perfil completo (/account/profile/) com upload/preview e remoção instantânea de foto de perfil, avatar na topbar, cargo, telefone/WhatsApp, histórico de eventos de segurança e gestão de sessões ativas com encerramento remoto de outros dispositivos.
- Endereço Inteligente Bidirecional no cadastro de clientes: busca automática de CEP ao completar 8 dígitos (ViaCEP com fallback BrasilAPI) e autocomplete ao digitar o logradouro (ViaCEP + OpenStreetMap/Nominatim) preenchendo CEP e demais campos automaticamente.

### Correção
- Corrigido o carregamento automático dos campos atuais da conta (nome, sobrenome, usuário e e-mail) ao abrir a página Meu Perfil.

### Melhoria
- Contatos Adicionais modernizados sem checkbox de exclusão: botão '+ Adicionar Contato' dinâmico e remoção instantânea de contatos salvos com modal de confirmação estilizado.

## [0.12.0] - 2026-12-15 — Gestão de Usuários, Ficha Cadastral Completa & Onboarding Zero-Knowledge
> Implementa Política de Senhas Fortes (complexidade, histórico e troca obrigatória), adiciona Meu Perfil e Gestão de Usuários da plataforma, expande a ficha cadastral completa de clientes com busca por CEP e introduz onboarding Zero-Knowledge no Portal.

### Infra & Segurança
- Política de Senhas Fortes (mínimo 12 caracteres com complexidade completa), histórico bloqueando reutilização das últimas 4 senhas e troca obrigatória no 1º acesso.

### Novidade
- Tela Meu Perfil (/account/profile/) com confirmação de senha ao alterar e-mail/usuário e Gestão de Usuários (/users/) com filtros de segurança 2FA/Passkey e trava anti-lockout.
- Onboarding Zero-Knowledge no Novo Acesso ao Portal e na criação de equipe via Link Único de Ativação (24h) ou Senha Temporária de 16 caracteres com troca forçada no 1º login.

### Melhoria
- Ficha cadastral completa de clientes (dados fiscais, endereço com preenchimento automático via ViaCEP, representante legal e helper get_document_context() pronto para contratos).

## [0.11.0] - 2026-12-15 — Chaves de Acesso (Passkeys / WebAuthn) & Recuperação Blindada
> Adiciona login sem senha via Passkeys/WebAuthn (Bitwarden, Apple, Windows Hello e chaves FIDO2), recuperação blindada de conta com quarentena de segurança, redefinição de senha preservando 2FA e trilha imutável de auditoria.

### Novidade
- Cadastro, gerenciamento e login direto com Chaves de Acesso (Passkeys / WebAuthn FIDO2) com suporte a Discoverable Credentials e detecção de clonagem via sign_count.

### Infra & Segurança
- Recuperação blindada de perda de autenticador ou Passkey (/account/recovery/) com código OTP por e-mail, quarentena de segurança de 48h e cancelamento em 1 clique.
- Fluxo de esquecimento de senha (/account/password/reset/) com validade de 15 minutos, revogação de sessões ativas e preservação intacta de 2FA e Passkeys.

### Melhoria
- Trilha de 'Atividade Recente de Segurança' (SecurityAuditLog) no perfil 2FA e comando CLI de emergência manage.py reset_user_2fa.

## [0.10.0] - 2026-12-15 — Changelog da Plataforma & Pop-up de Novidades
> Introduz a central oficial de novidades da VETTRYX Hub com controle individual de leitura por usuário, pop-up automático pós-atualização e linha do tempo completa das versões.

### Novidade
- Pop-up automático 'Novidades da Atualização' exibido uma única vez por usuário a cada nova versão com confirmação persistida via POST /changelog/ack/.
- Página dedicada /changelog/ com linha do tempo completa das versões, aviso de canal de pré-lançamento (0.x.x) e badges categorizados.

### Melhoria
- Badge interativo de versão na topbar com indicador pulsante de novidades não lidas e atalho 'Novidades' na sidebar.

### Infra & Segurança
- Sincronização da versão corrente entre pyproject.toml e changelog_data.py com cobertura automatizada de SemVer e estado de leitura.

## [0.9.0] - 2026-12-14 — Motor de Paleta Dinâmica & Matriz Tonal (Estilo Office)
> Evolução do motor White-Label com cálculo matemático de 5 variações tonais por cor (estilo Microsoft Office), suporte flexível de 1 a 20 cores e exposição via CSS e JSON.

### Novidade
- Motor matemático independente (color_engine.py) com tratamento dedicado para cores muito claras, muito escuras e cromáticas.
- Editor flexível em /settings/theme/ com matriz visual estilo Office atualizada ao vivo e cópia do código HEX com um clique.
- Novo endpoint público GET /api/v1/theme/ e tokens dinâmicos --brand-color-* servidos em /theme.css.

### Melhoria
- Fallbacks semânticos automáticos para paletas reduzidas (1 a 4 cores) com retrocompatibilidade total com os 5 campos legados.

## [0.8.0] - 2026-12-12 — Publicação Automática de Releases & Hierarquia Core/Addon
> Estabelece a hierarquia estrita entre módulos Core e Addons nas licenças e habilita publicação contínua de pacotes via GitHub Actions.

### Novidade
- Hierarquia parent_core em módulos com validação de plataforma e filtro dinâmico na interface administrativa.
- Endpoint CI/CD POST /api/v1/releases/publish/ autenticado por VETTRYX_CI_PUBLISH_TOKEN e workflow reutilizável publish-release.yml.

### Infra & Segurança
- Travas anti-mistura de Cores/plataformas em licenças, ativação automática do Core Pai e filtragem da vitrine no Sync e no Portal do Cliente.

## [0.7.0] - 2026-12-10 — Portal do Cliente Multi-Tenant
> Lança o portal dedicado para clientes finais acompanharem suas licenças, chaves de API e atualizações disponíveis com isolamento rigoroso.

### Novidade
- App portal (/portal/) com vínculo ClientUser (papéis owner e member), dashboard isolado, detalhe de licença e vitrine de expansão.

### Infra & Segurança
- Isolamento Staff vs. Cliente (StaffRequiredMixin e PortalClientRequiredMixin), proteção Anti-IDOR e roteamento inteligente pós-login.

### Melhoria
- Exibição mascarada da api_key com revelação/cópia segura e gestão de acessos do portal diretamente na ficha do cliente.

## [0.6.0] - 2026-12-08 — Segurança 2FA, CORS, Rate Limiting & Testes E2E
> Endurecimento de segurança para operação em produção com autenticação em dois fatores, controle de taxa na API e suíte ponta a ponta.

### Infra & Segurança
- Ativação do 2FA (django-two-factor-auth com TOTP e códigos de backup) com telas customizadas alinhadas aos Design Tokens White-Label.
- Configuração de CORS restrito a /api/*, headers de segurança HTTP/HSTS e throttling por api_key (LicenseRateThrottle).

### Melhoria
- Suíte E2E cobrindo instalação limpa e ciclo completo de licenciamento, além da documentação técnica consolidada no README.md.

## [0.5.0] - 2026-12-06 — Integração do Ecossistema (Heartbeat & SDK Python)
> Conecta o Control Plane às aplicações clientes (VETTRYX WP Core e VETTRYX OS) com monitoramento de saúde em tempo real e cliente Python oficial.

### Novidade
- Endpoint POST /api/v1/licenses/heartbeat/ e indicador de saúde das instâncias (Online, Sem sinal >24h, Nunca conectou).
- Cliente Python oficial VettryxHubClient com verificação de integridade SHA-256 e contrato formal para vettryx-wp-core.

### Melhoria
- Card 'Conectar Aplicação' no detalhe da licença com snippets prontos para WordPress e Django.

## [0.4.0] - 2026-12-04 — Instalador Gráfico Zero-Terminal (Setup Wizard)
> Permite provisionar uma instância limpa do VETTRYX Hub inteiramente pelo navegador, sem edição manual de arquivos de configuração.

### Novidade
- Assistente guiado em 4 passos (/setup/) com verificação de ambiente, teste de conexão SQLite/PostgreSQL/MySQL, branding inicial e criação do admin.

### Infra & Segurança
- SetupRequiredMiddleware com persistência atômica em config/instance.json e bloqueio automático de /setup/ após a conclusão.

## [0.3.0] - 2026-12-02 — Central de Releases & Auto-Update (1 Clique)
> Adiciona gerenciamento de versões SemVer 2.0 com integridade SHA-256 e distribuição segura de pacotes para produtos WordPress e Django.

### Novidade
- App releases com cálculo automático de SHA-256, tamanho do pacote, comparação SemVer 2.0 e auditoria imutável de downloads.
- Endpoints autenticados GET /api/v1/releases/check/ e GET /api/v1/releases/<id>/download/ com streaming e header X-Package-SHA256.

## [0.2.0] - 2026-11-30 — Interface Web Moderna & Motor White-Label
> Cria a interface web própria fora do Django Admin com Tailwind CSS, HTMX, Alpine.js e identidade visual personalizável via CSS Variables.

### Novidade
- Dashboard com KPIs reais, CRUDs web HTMX para clientes, módulos, licenças e visualizador de telemetria com drawer JSON.
- Modelo BrandTheme e endpoint público /theme.css com alternador de modo Claro/Escuro e estáticos 100% desacoplados dos templates.

### Infra & Segurança
- Whitelist obrigatória de ordenação em CommonListView e auditoria automatizada proibindo CSS/JS inline nos templates.

## [0.1.0] - 2026-11-28 — Blindagem do Core & Fundação de Testes
> Consolida a governança do repositório, corrige vulnerabilidades críticas de licenciamento e estabelece a suíte inicial de testes automatizados.

### Correção
- Campo dedicado License.api_key permitindo rotação segura in-place sem duplicar registros nem perder permissões ou logs.

### Infra & Segurança
- Bloqueio de licenças expiradas e clientes inativos na autenticação M2M, SFTPStorage restrito à produção e lock transacional em Client.uid.

### Melhoria
- Eliminação de N+1 em LicenseSyncAPIView, remoção de IDs hardcoded em contatos e sincronização de dependências via Poetry.
