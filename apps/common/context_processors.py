"""
==============================================================================
Módulo: Context Processors (Common)
Caminho: apps/common/context_processors.py
==============================================================================

Injeta os Design Tokens do tema ativo (`BrandTheme`) e o estado do changelog
da plataforma (`platform_changelog`) em todos os templates.
"""

from django.db import OperationalError, ProgrammingError
from security.models import UserSecurityState
from security.services import get_user_initials

from common.changelog_data import get_latest_release
from common.models import BrandTheme, UserChangelogState

WHATS_NEW_EXCLUDED_PREFIXES = ("/setup/", "/account/login/", "/changelog/")


def brand_theme(request):
    """Disponibiliza `brand_theme` globalmente no contexto dos templates."""
    return {"brand_theme": BrandTheme.get_active()}


def user_profile_meta(request):
    """Disponibiliza avatar URL e iniciais do usuário autenticado na topbar."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {
            "current_user_avatar_url": "",
            "current_user_initials": "",
        }

    avatar_url = ""
    try:
        state = UserSecurityState.objects.filter(user=user).only("avatar").first()
        if state and state.avatar:
            avatar_url = state.avatar.url
    except (OperationalError, ProgrammingError, ValueError):
        avatar_url = ""

    return {
        "current_user_avatar_url": avatar_url,
        "current_user_initials": get_user_initials(user),
    }


def platform_changelog(request):
    """
    Disponibiliza versão corrente, última release e flags de exibição do pop-up
    "Novidades da Atualização" por usuário autenticado.
    """
    latest_release = get_latest_release()
    current_version = latest_release["version"]
    platform_channel = latest_release["channel"]

    has_unseen_release = False
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        try:
            last_seen = (
                UserChangelogState.objects.filter(user=user)
                .values_list("last_seen_version", flat=True)
                .first()
                or ""
            )
            has_unseen_release = last_seen != current_version
        except (OperationalError, ProgrammingError):
            has_unseen_release = False

    request_path = getattr(request, "path", "") or ""
    show_whats_new_modal = has_unseen_release and not request_path.startswith(
        WHATS_NEW_EXCLUDED_PREFIXES
    )

    return {
        "platform_version": current_version,
        "platform_channel": platform_channel,
        "latest_platform_release": latest_release,
        "has_unseen_release": has_unseen_release,
        "show_whats_new_modal": show_whats_new_modal,
    }
