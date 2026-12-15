"""
==============================================================================
Módulo: Histórico Estruturado de Versões da Plataforma (Changelog Data)
Caminho: apps/common/changelog_data.py
==============================================================================

Fonte única da verdade para a versão corrente do VETTRYX Hub e para o
histórico completo de releases exibido no pop-up "Novidades da Atualização"
e na página `/changelog/`.
"""

from __future__ import annotations

import copy
from typing import Any

ALLOWED_NOTE_CATEGORIES = (
    "Novidade",
    "Melhoria",
    "Correção",
    "Infra & Segurança",
)

PLATFORM_RELEASES: list[dict[str, Any]] = [
    {
        "version": "0.15.0",
        "title": "Correção do Autocomplete de Endereço, Titular PF & Suporte a Clientes Internacionais",
        "channel": "pre-release",
        "released_at": "2026-12-15",
        "summary": (
            "Corrige definitivamente o preenchimento do autocomplete de endereço com enriquecimento "
            "oficial de CEP/bairro via ViaCEP, adiciona suporte completo a clientes do exterior "
            "(Tax ID, Postal Code, País e estados internacionais) e inclui sincronização automática "
            "de Representante Legal para Pessoa Física."
        ),
        "notes": [
            {
                "category": "Correção",
                "text": (
                    "Autocomplete de endereço corrigido: resultados do Nominatim no Brasil sem CEP ou bairro "
                    "agora são enriquecidos automaticamente via ViaCEP por logradouro, eliminando valores "
                    "inválidos como 00000-000 e preenchendo todos os campos de endereço com confiabilidade."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Suporte completo a Clientes do Exterior (is_international + country): adaptação automática "
                    "de rótulos e máscaras (Tax ID / EIN / NIF / VAT, Postal Code / ZIP, Estado/Província livre, "
                    "telefone internacional, ocultação de campos fiscais BR e busca de endereço global)."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Checkbox 'Mesmos dados de Dados Cadastrais & Fiscais (Pessoa Física)' no Representante Legal, "
                    "espelhando automaticamente nome, CPF, e-mail e telefone do titular PF no front-end e no backend."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Badge 'Exterior' + País na listagem e nos detalhes de clientes, preservando documentos "
                    "internacionais sem aplicar pontuação brasileira."
                ),
            },
        ],
    },
    {
        "version": "0.14.0",
        "title": "Sidebar Fixa, Endereço Bidirecional Corrigido, Contatos Dinâmicos & Máscaras Automáticas",
        "channel": "pre-release",
        "released_at": "2026-12-15",
        "summary": (
            "Fixa a barra lateral esquerda em telas desktop, aprimora o parser e preenchimento "
            "bidirecional de endereço, corrige a adição dinâmica de contatos adicionais e introduz "
            "um motor global de máscaras automáticas e formatação visual em todo o Hub."
        ),
        "notes": [
            {
                "category": "Melhoria",
                "text": (
                    "Sidebar esquerda fixa no desktop (position: sticky com rolagem própria) enquanto "
                    "apenas a área principal rola verticalmente, mantendo o drawer deslizante no mobile."
                ),
            },
            {
                "category": "Correção",
                "text": (
                    "Busca bidirecional de endereço aprimorada: CEP com sanitização e fallback ViaCEP/BrasilAPI, "
                    "autocomplete por logradouro separando rua, bairro, cidade, UF e CEP com complemento automático "
                    "e foco direto no campo Número."
                ),
            },
            {
                "category": "Correção",
                "text": (
                    "Botão '+ Adicionar Contato' corrigido com delegação de eventos e template oculto "
                    "(data-contact-empty-form), permitindo adicionar múltiplas linhas e remover linhas novas imediatamente."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Motor global de máscaras automáticas (CPF, CNPJ dinâmico, telefones nacionais/internacionais, "
                    "CEP, UF e máscara adaptativa por Tipo nos Contatos Adicionais) + formatação visual de "
                    "documentos, telefones e CEPs nas listagens e detalhes."
                ),
            },
        ],
    },
    {
        "version": "0.13.0",
        "title": "Perfil Completo, Endereço Inteligente Bidirecional & Ações Instantâneas",
        "channel": "pre-release",
        "released_at": "2026-12-15",
        "summary": (
            "Evolui a tela Meu Perfil com foto de avatar, dados profissionais e gestão de sessões ativas, "
            "introduz busca bidirecional inteligente de endereço (CEP e logradouro com fallback automático) "
            "e moderniza os Contatos Adicionais com adição dinâmica e remoção instantânea via modal."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "Meu Perfil completo (/account/profile/) com upload/preview e remoção instantânea de foto "
                    "de perfil, avatar na topbar, cargo, telefone/WhatsApp, histórico de eventos de segurança "
                    "e gestão de sessões ativas com encerramento remoto de outros dispositivos."
                ),
            },
            {
                "category": "Correção",
                "text": (
                    "Corrigido o carregamento automático dos campos atuais da conta (nome, sobrenome, usuário "
                    "e e-mail) ao abrir a página Meu Perfil."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Endereço Inteligente Bidirecional no cadastro de clientes: busca automática de CEP ao "
                    "completar 8 dígitos (ViaCEP com fallback BrasilAPI) e autocomplete ao digitar o logradouro "
                    "(ViaCEP + OpenStreetMap/Nominatim) preenchendo CEP e demais campos automaticamente."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Contatos Adicionais modernizados sem checkbox de exclusão: botão '+ Adicionar Contato' "
                    "dinâmico e remoção instantânea de contatos salvos com modal de confirmação estilizado."
                ),
            },
        ],
    },
    {
        "version": "0.12.0",
        "title": "Gestão de Usuários, Ficha Cadastral Completa & Onboarding Zero-Knowledge",
        "channel": "pre-release",
        "released_at": "2026-12-15",
        "summary": (
            "Implementa Política de Senhas Fortes (complexidade, histórico e troca obrigatória), "
            "adiciona Meu Perfil e Gestão de Usuários da plataforma, expande a ficha cadastral completa "
            "de clientes com busca por CEP e introduz onboarding Zero-Knowledge no Portal."
        ),
        "notes": [
            {
                "category": "Infra & Segurança",
                "text": (
                    "Política de Senhas Fortes (mínimo 12 caracteres com complexidade completa), "
                    "histórico bloqueando reutilização das últimas 4 senhas e troca obrigatória no 1º acesso."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Tela Meu Perfil (/account/profile/) com confirmação de senha ao alterar e-mail/usuário "
                    "e Gestão de Usuários (/users/) com filtros de segurança 2FA/Passkey e trava anti-lockout."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Onboarding Zero-Knowledge no Novo Acesso ao Portal e na criação de equipe via Link Único "
                    "de Ativação (24h) ou Senha Temporária de 16 caracteres com troca forçada no 1º login."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Ficha cadastral completa de clientes (dados fiscais, endereço com preenchimento automático "
                    "via ViaCEP, representante legal e helper get_document_context() pronto para contratos)."
                ),
            },
        ],
    },
    {
        "version": "0.11.0",
        "title": "Chaves de Acesso (Passkeys / WebAuthn) & Recuperação Blindada",
        "channel": "pre-release",
        "released_at": "2026-12-15",
        "summary": (
            "Adiciona login sem senha via Passkeys/WebAuthn (Bitwarden, Apple, Windows Hello "
            "e chaves FIDO2), recuperação blindada de conta com quarentena de segurança, "
            "redefinição de senha preservando 2FA e trilha imutável de auditoria."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "Cadastro, gerenciamento e login direto com Chaves de Acesso (Passkeys / "
                    "WebAuthn FIDO2) com suporte a Discoverable Credentials e detecção de clonagem via sign_count."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "Recuperação blindada de perda de autenticador ou Passkey (/account/recovery/) "
                    "com código OTP por e-mail, quarentena de segurança de 48h e cancelamento em 1 clique."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "Fluxo de esquecimento de senha (/account/password/reset/) com validade de 15 minutos, "
                    "revogação de sessões ativas e preservação intacta de 2FA e Passkeys."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Trilha de 'Atividade Recente de Segurança' (SecurityAuditLog) no perfil 2FA e "
                    "comando CLI de emergência manage.py reset_user_2fa."
                ),
            },
        ],
    },
    {
        "version": "0.10.0",
        "title": "Changelog da Plataforma & Pop-up de Novidades",
        "channel": "pre-release",
        "released_at": "2026-12-15",
        "summary": (
            "Introduz a central oficial de novidades da VETTRYX Hub com controle individual "
            "de leitura por usuário, pop-up automático pós-atualização e linha do tempo "
            "completa das versões."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "Pop-up automático 'Novidades da Atualização' exibido uma única vez "
                    "por usuário a cada nova versão com confirmação persistida via POST /changelog/ack/."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Página dedicada /changelog/ com linha do tempo completa das versões, "
                    "aviso de canal de pré-lançamento (0.x.x) e badges categorizados."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Badge interativo de versão na topbar com indicador pulsante de novidades "
                    "não lidas e atalho 'Novidades' na sidebar."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "Sincronização da versão corrente entre pyproject.toml e changelog_data.py "
                    "com cobertura automatizada de SemVer e estado de leitura."
                ),
            },
        ],
    },
    {
        "version": "0.9.0",
        "title": "Motor de Paleta Dinâmica & Matriz Tonal (Estilo Office)",
        "channel": "pre-release",
        "released_at": "2026-12-14",
        "summary": (
            "Evolução do motor White-Label com cálculo matemático de 5 variações tonais "
            "por cor (estilo Microsoft Office), suporte flexível de 1 a 20 cores e "
            "exposição via CSS e JSON."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "Motor matemático independente (color_engine.py) com tratamento dedicado "
                    "para cores muito claras, muito escuras e cromáticas."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Editor flexível em /settings/theme/ com matriz visual estilo Office "
                    "atualizada ao vivo e cópia do código HEX com um clique."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Novo endpoint público GET /api/v1/theme/ e tokens dinâmicos --brand-color-* "
                    "servidos em /theme.css."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Fallbacks semânticos automáticos para paletas reduzidas (1 a 4 cores) "
                    "com retrocompatibilidade total com os 5 campos legados."
                ),
            },
        ],
    },
    {
        "version": "0.8.0",
        "title": "Publicação Automática de Releases & Hierarquia Core/Addon",
        "channel": "pre-release",
        "released_at": "2026-12-12",
        "summary": (
            "Estabelece a hierarquia estrita entre módulos Core e Addons nas licenças e "
            "habilita publicação contínua de pacotes via GitHub Actions."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "Hierarquia parent_core em módulos com validação de plataforma e "
                    "filtro dinâmico na interface administrativa."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Endpoint CI/CD POST /api/v1/releases/publish/ autenticado por "
                    "VETTRYX_CI_PUBLISH_TOKEN e workflow reutilizável publish-release.yml."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "Travas anti-mistura de Cores/plataformas em licenças, ativação automática "
                    "do Core Pai e filtragem da vitrine no Sync e no Portal do Cliente."
                ),
            },
        ],
    },
    {
        "version": "0.7.0",
        "title": "Portal do Cliente Multi-Tenant",
        "channel": "pre-release",
        "released_at": "2026-12-10",
        "summary": (
            "Lança o portal dedicado para clientes finais acompanharem suas licenças, "
            "chaves de API e atualizações disponíveis com isolamento rigoroso."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "App portal (/portal/) com vínculo ClientUser (papéis owner e member), "
                    "dashboard isolado, detalhe de licença e vitrine de expansão."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "Isolamento Staff vs. Cliente (StaffRequiredMixin e PortalClientRequiredMixin), "
                    "proteção Anti-IDOR e roteamento inteligente pós-login."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Exibição mascarada da api_key com revelação/cópia segura e gestão de "
                    "acessos do portal diretamente na ficha do cliente."
                ),
            },
        ],
    },
    {
        "version": "0.6.0",
        "title": "Segurança 2FA, CORS, Rate Limiting & Testes E2E",
        "channel": "pre-release",
        "released_at": "2026-12-08",
        "summary": (
            "Endurecimento de segurança para operação em produção com autenticação em "
            "dois fatores, controle de taxa na API e suíte ponta a ponta."
        ),
        "notes": [
            {
                "category": "Infra & Segurança",
                "text": (
                    "Ativação do 2FA (django-two-factor-auth com TOTP e códigos de backup) "
                    "com telas customizadas alinhadas aos Design Tokens White-Label."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "Configuração de CORS restrito a /api/*, headers de segurança HTTP/HSTS "
                    "e throttling por api_key (LicenseRateThrottle)."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Suíte E2E cobrindo instalação limpa e ciclo completo de licenciamento, "
                    "além da documentação técnica consolidada no README.md."
                ),
            },
        ],
    },
    {
        "version": "0.5.0",
        "title": "Integração do Ecossistema (Heartbeat & SDK Python)",
        "channel": "pre-release",
        "released_at": "2026-12-06",
        "summary": (
            "Conecta o Control Plane às aplicações clientes (VETTRYX WP Core e VETTRYX OS) "
            "com monitoramento de saúde em tempo real e cliente Python oficial."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "Endpoint POST /api/v1/licenses/heartbeat/ e indicador de saúde das "
                    "instâncias (Online, Sem sinal >24h, Nunca conectou)."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Cliente Python oficial VettryxHubClient com verificação de integridade "
                    "SHA-256 e contrato formal para vettryx-wp-core."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Card 'Conectar Aplicação' no detalhe da licença com snippets prontos "
                    "para WordPress e Django."
                ),
            },
        ],
    },
    {
        "version": "0.4.0",
        "title": "Instalador Gráfico Zero-Terminal (Setup Wizard)",
        "channel": "pre-release",
        "released_at": "2026-12-04",
        "summary": (
            "Permite provisionar uma instância limpa do VETTRYX Hub inteiramente pelo "
            "navegador, sem edição manual de arquivos de configuração."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "Assistente guiado em 4 passos (/setup/) com verificação de ambiente, "
                    "teste de conexão SQLite/PostgreSQL/MySQL, branding inicial e criação do admin."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "SetupRequiredMiddleware com persistência atômica em config/instance.json "
                    "e bloqueio automático de /setup/ após a conclusão."
                ),
            },
        ],
    },
    {
        "version": "0.3.0",
        "title": "Central de Releases & Auto-Update (1 Clique)",
        "channel": "pre-release",
        "released_at": "2026-12-02",
        "summary": (
            "Adiciona gerenciamento de versões SemVer 2.0 com integridade SHA-256 e "
            "distribuição segura de pacotes para produtos WordPress e Django."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "App releases com cálculo automático de SHA-256, tamanho do pacote, "
                    "comparação SemVer 2.0 e auditoria imutável de downloads."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Endpoints autenticados GET /api/v1/releases/check/ e "
                    "GET /api/v1/releases/<id>/download/ com streaming e header X-Package-SHA256."
                ),
            },
        ],
    },
    {
        "version": "0.2.0",
        "title": "Interface Web Moderna & Motor White-Label",
        "channel": "pre-release",
        "released_at": "2026-11-30",
        "summary": (
            "Cria a interface web própria fora do Django Admin com Tailwind CSS, HTMX, "
            "Alpine.js e identidade visual personalizável via CSS Variables."
        ),
        "notes": [
            {
                "category": "Novidade",
                "text": (
                    "Dashboard com KPIs reais, CRUDs web HTMX para clientes, módulos, "
                    "licenças e visualizador de telemetria com drawer JSON."
                ),
            },
            {
                "category": "Novidade",
                "text": (
                    "Modelo BrandTheme e endpoint público /theme.css com alternador de "
                    "modo Claro/Escuro e estáticos 100% desacoplados dos templates."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "Whitelist obrigatória de ordenação em CommonListView e auditoria "
                    "automatizada proibindo CSS/JS inline nos templates."
                ),
            },
        ],
    },
    {
        "version": "0.1.0",
        "title": "Blindagem do Core & Fundação de Testes",
        "channel": "pre-release",
        "released_at": "2026-11-28",
        "summary": (
            "Consolida a governança do repositório, corrige vulnerabilidades críticas "
            "de licenciamento e estabelece a suíte inicial de testes automatizados."
        ),
        "notes": [
            {
                "category": "Correção",
                "text": (
                    "Campo dedicado License.api_key permitindo rotação segura in-place "
                    "sem duplicar registros nem perder permissões ou logs."
                ),
            },
            {
                "category": "Infra & Segurança",
                "text": (
                    "Bloqueio de licenças expiradas e clientes inativos na autenticação M2M, "
                    "SFTPStorage restrito à produção e lock transacional em Client.uid."
                ),
            },
            {
                "category": "Melhoria",
                "text": (
                    "Eliminação de N+1 em LicenseSyncAPIView, remoção de IDs hardcoded em "
                    "contatos e sincronização de dependências via Poetry."
                ),
            },
        ],
    },
]


def get_platform_releases() -> list[dict[str, Any]]:
    """Retorna cópia da lista completa de releases ordenadas da mais recente à inicial."""
    return copy.deepcopy(PLATFORM_RELEASES)


def get_latest_release() -> dict[str, Any]:
    """Retorna os metadados completos da versão mais recente da plataforma."""
    return copy.deepcopy(PLATFORM_RELEASES[0])


def get_current_version() -> str:
    """Retorna a string SemVer da versão corrente em execução."""
    return PLATFORM_RELEASES[0]["version"]
