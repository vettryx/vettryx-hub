# vettryx_hub/settings.py

"""
Configurações do Django para o projeto VETTRYX Hub.
Baseado na estrutura com Pathlib e boas práticas de desenvolvimento.
"""

# Importações
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from vettryx_hub.instance_config import (
    build_database_config,
    get_default_config_path,
    load_instance_config,
)

# --- CONFIGURAÇÃO DE PATHS ---
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR / "apps"))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# --- CONFIGURAÇÃO GRAVÁVEL DA INSTÂNCIA (SETUP WIZARD) ---
TESTING = "test" in sys.argv
INSTANCE_CONFIG_PATH = get_default_config_path(BASE_DIR)
_INSTANCE_CONFIG = load_instance_config(INSTANCE_CONFIG_PATH)
_HAS_INSTALLED_CONFIG = bool(_INSTANCE_CONFIG and _INSTANCE_CONFIG.get("installed") is True)
SETUP_WIZARD_BYPASS = TESTING

# --- CONFIGURAÇÃO DE SEGURANÇA ---
if _HAS_INSTALLED_CONFIG and _INSTANCE_CONFIG:
    SECRET_KEY = _INSTANCE_CONFIG.get("secret_key") or os.getenv("SECRET_KEY")
    DEBUG = bool(_INSTANCE_CONFIG.get("debug", False))
    ALLOWED_HOSTS = list(_INSTANCE_CONFIG.get("allowed_hosts") or ["127.0.0.1", "localhost"])
else:
    SECRET_KEY = os.getenv("SECRET_KEY") or "vettryx-hub-setup-mode-temporary-key"
    DEBUG = os.getenv("DEBUG", "False") == "True"
    ALLOWED_HOSTS = [
        host.strip()
        for host in os.getenv("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
        if host.strip()
    ]

if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.getenv("RENDER_EXTERNAL_HOSTNAME"))

# --- CONFIGURAÇÃO DE APLICATIVOS ---
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Autenticação de dois fatores (2FA)
    "django_otp",
    "django_otp.plugins.otp_static",
    "django_otp.plugins.otp_totp",
    "two_factor",
    # Aplicativos de terceiros
    "corsheaders",
    "axes",
    "rest_framework",
    "storages",
    "vettryx_ui_core",
    # Aplicativos locais
    "common",
    "clients",
    "licenses",
    "modules",
    "telemetry",
    "releases",
    "installer",
    "portal",
    "security",
]

# --- CONFIGURAÇÃO DE MIDDLEWARE ---
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "installer.middleware.SetupRequiredMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "common.middleware.ForcePasswordChangeMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",
]

# --- CONFIGURAÇÃO DE ROTAS ---
ROOT_URLCONF = "vettryx_hub.urls"

# --- CONFIGURAÇÃO DE TEMPLATES ---
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "vettryx_ui_core.context_processors.brand_theme",
                "vettryx_ui_core.context_processors.ui_navigation",
                "common.context_processors.platform_changelog",
                "common.context_processors.user_profile_meta",
            ],
            # "libraries": {
            #    "custom_filters": "templatetags.custom_filters",
            # },
        },
    },
]

# --- CONFIGURAÇÃO DE WSGI ---
WSGI_APPLICATION = "vettryx_hub.wsgi.application"


# --- CONFIGURAÇÃO DE BANCO DE DADOS ---
USE_MYSQL = os.getenv("USE_MYSQL", "False").lower() in ("true", "1", "yes")
TEST_USE_MYSQL = os.getenv("TEST_USE_MYSQL", "False").lower() in ("true", "1", "yes")
DB_ENGINE_ENV = os.getenv("DB_ENGINE", "").strip().lower()

if TESTING and not TEST_USE_MYSQL:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
elif _HAS_INSTALLED_CONFIG and _INSTANCE_CONFIG and _INSTANCE_CONFIG.get("database"):
    DATABASES = {
        "default": build_database_config(_INSTANCE_CONFIG["database"], BASE_DIR)
    }
elif USE_MYSQL or "mysql" in DB_ENGINE_ENV:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.getenv("DB_NAME"),
            "USER": os.getenv("DB_USER"),
            "PASSWORD": os.getenv("DB_PASSWORD"),
            "HOST": os.getenv("DB_HOST"),
            "PORT": os.getenv("DB_PORT", "3306"),
            "OPTIONS": {
                "charset": "utf8mb4",
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
            },
        }
    }
elif "postgres" in DB_ENGINE_ENV:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME"),
            "USER": os.getenv("DB_USER"),
            "PASSWORD": os.getenv("DB_PASSWORD"),
            "HOST": os.getenv("DB_HOST"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# --- CONFIGURAÇÃO DE TESTES ---
TEST_RUNNER = "common.test_runner.AppsDiscoverRunner"
if TESTING:
    PASSWORD_HASHERS = [
        "django.contrib.auth.hashers.MD5PasswordHasher",
    ]


# --- CONFIGURAÇÃO DE VALIDAÇÃO DE SENHA ---
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
    {
        "NAME": "common.validators.PCIPasswordComplexityValidator",
    },
]

# --- CONFIGURAÇÃO DE AUTHENTICATION BACKENDS ---
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# --- CONFIGURAÇÃO DE LOGIN E REDIRECT (2FA) ---
LOGIN_URL = "two_factor:login"
LOGIN_REDIRECT_URL = "common:post_login_redirect"
LOGOUT_REDIRECT_URL = "two_factor:login"

# --- CONFIGURAÇÃO WEBAUTHN / PASSKEYS E RECUPERAÇÃO BLINDADA ---
WEBAUTHN_RP_ID = os.getenv("WEBAUTHN_RP_ID", "").strip()
WEBAUTHN_RP_NAME = os.getenv("WEBAUTHN_RP_NAME", "VETTRYX Hub").strip() or "VETTRYX Hub"
WEBAUTHN_ORIGIN = os.getenv("WEBAUTHN_ORIGIN", "").strip()
PASSWORD_RESET_TIMEOUT = 900  # 15 minutos
SECURITY_RECOVERY_COOLDOWN_HOURS = int(os.getenv("SECURITY_RECOVERY_COOLDOWN_HOURS", "48"))

# --- CONFIGURAÇÃO DE E-MAIL (FALLBACK SEGURO PARA CONSOLE SEM SMTP) ---
EMAIL_HOST = os.getenv("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.getenv("EMAIL_PORT") or 587)
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").lower() in ("true", "1", "yes")
EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", "False").lower() in ("true", "1", "yes")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "VETTRYX Hub <no-reply@vettryx.com.br>")
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "").strip() or (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)

# --- CONFIGURAÇÃO DE INTERNACIONALIZAÇÃO ---
LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_L10N = True
USE_TZ = True


# --- CONFIGURAÇÃO DE ARQUIVOS ESTÁTICOS ---
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# --- CONFIGURAÇÃO DE ARQUIVOS DE MÍDIA ---
MEDIA_ROOT = BASE_DIR / "media"

SFTP_HOST = os.getenv("SFTP_HOST")
SFTP_ROOT_PATH = os.getenv("SFTP_ROOT_PATH")
SFTP_USER = os.getenv("SFTP_USER")
SFTP_PASSWORD = os.getenv("SFTP_PASSWORD")
USE_SFTP_STORAGE = not DEBUG and all(
    [SFTP_HOST, SFTP_ROOT_PATH, SFTP_USER, SFTP_PASSWORD]
)

if USE_SFTP_STORAGE:
    MEDIA_URL = os.getenv("SFTP_PUBLIC_URL", "/media/")
    DEFAULT_FILE_STORAGE_CONFIG = {
        "BACKEND": "storages.backends.sftpstorage.SFTPStorage",
        "OPTIONS": {
            "host": SFTP_HOST,
            "root_path": SFTP_ROOT_PATH,
            "params": {
                "port": int(os.getenv("SFTP_PORT") or 22),
                "username": SFTP_USER,
                "password": SFTP_PASSWORD,
                "allow_agent": False,
                "look_for_keys": False,
            },
            "file_mode": 0o644,
        },
    }
else:
    MEDIA_URL = "/media/"
    DEFAULT_FILE_STORAGE_CONFIG = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    }

# --- CONFIGURAÇÃO DE ARMAZENAMENTO ---
STORAGES = {
    # 1. Arquivos Estáticos (CSS/JS) - Whitenoise
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG and not TESTING
        else "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
    # 2. Arquivos de Mídia (Uploads) - SFTP em produção ou FileSystem local em desenvolvimento
    "default": DEFAULT_FILE_STORAGE_CONFIG,
}

# --- CONFIGURAÇÃO DE SESSÕES ---
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
if not _HAS_INSTALLED_CONFIG and not TESTING:
    # Permite o fluxo /setup/ funcionar antes mesmo da tabela django_session existir
    SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"

# --- CONFIGURAÇÃO DE CACHE ---
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "vettryx-hub-default-cache",
    }
}

# --- CONFIGURAÇÃO DE CORS (API) ---
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
CORS_URLS_REGEX = r"^/api/.*$"

# --- CONFIGURAÇÃO DE SEGURANÇA & HEADERS ---
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"

if not DEBUG:
    if not TESTING:
        SESSION_COOKIE_SECURE = True
        CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = os.getenv("SECURE_SSL_REDIRECT", "False").lower() in (
        "true",
        "1",
        "yes",
    )
    SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS") or 0)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = os.getenv(
        "SECURE_HSTS_INCLUDE_SUBDOMAINS", "False"
    ).lower() in ("true", "1", "yes")
    if os.getenv("USE_PROXY_SSL_HEADER", "False").lower() in ("true", "1", "yes"):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# --- CONFIGURAÇÃO DE SEGURANÇA CONTRA FORÇA BRUTA (AXES) ---
AXES_FAILURE_LIMIT = 5  # Quantas chances o usuário tem antes de ser bloqueado?
AXES_COOLOFF_TIME = 1  # Quanto tempo (em horas) ele fica bloqueado?

# COMO O BLOQUEIO DEVE FUNCIONAR (Sintaxe Nova)
# 'username' = Bloqueia só o usuário (padrão)
# 'ip' = Bloqueia o IP todo (afeta todo mundo naquele wifi)
# 'combination_user_and_ip' = Bloqueia aquele usuário especificamente naquele IP (Mais seguro e preciso)
AXES_LOCK_OUT_BY = "combination_user_and_ip"

# Resetar o contador se ele acertar a senha? (Sim)
AXES_RESET_ON_SUCCESS = True

# Mensagem de erro que aparece para o usuário (Opcional, mas boa prática)
AXES_LOCKOUT_TEMPLATE = None  # Usa o padrão do Django ou define um template seu depois
AXES_LOCKOUT_PARAMETERS = ["username", "ip_address"]

# --- CONFIGURAÇÃO DO VETTRYX UI CORE ---
VETTRYX_UI_APP_TITLE = "VETTRYX Hub"
VETTRYX_UI_BASE_TEMPLATE = "base.html"
VETTRYX_UI_PWA_ENABLED = True
VETTRYX_UI_PWA_OFFLINE_ENABLED = True
VETTRYX_UI_PWA_APP_ID = "/"
VETTRYX_UI_PWA_SHORT_NAME = "VETTRYX Hub"
VETTRYX_UI_PWA_START_URL = "/"
VETTRYX_UI_PWA_SCOPE = "/"
VETTRYX_UI_PWA_CACHE_PREFIX = "vettryx-hub"

VETTRYX_UI_NAVIGATION = [
    {"label": "Dashboard", "url_name": "common:dashboard", "icon": "home", "staff_only": True},
    {"label": "Clientes", "url_name": "clients:list", "icon": "users", "staff_only": True},
    {"label": "Módulos", "url_name": "modules:list", "icon": "layers", "staff_only": True},
    {"label": "Licenças", "url_name": "licenses:list", "icon": "key", "staff_only": True},
    {"label": "Releases", "url_name": "releases:list", "icon": "package", "staff_only": True},
    {"label": "Telemetria", "url_name": "telemetry:list", "icon": "activity", "staff_only": True},
    {"label": "Usuários", "url_name": "users:list", "icon": "shield", "staff_only": True},
    {
        "label": "Personalização",
        "url_name": "vettryx_ui:theme_settings",
        "icon": "palette",
        "staff_only": True,
    },
]

# --- TOKEN CI/CD DE PUBLICAÇÃO AUTOMÁTICA DE RELEASES & GITHUB SYNC ---
VETTRYX_CI_PUBLISH_TOKEN = os.getenv("VETTRYX_CI_PUBLISH_TOKEN", "").strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()

# --- CONFIGURAÇÕES DO DJANGO REST FRAMEWORK (API) ---
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "common.api_security.BearerLicenseAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "common.api_security.HasValidLicensePermission",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "common.throttling.LicenseRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "license_api": os.getenv("THROTTLE_RATE_LICENSE_API", "120/min"),
        "telemetry_api": os.getenv("THROTTLE_RATE_TELEMETRY_API", "300/min"),
        "releases_api": os.getenv("THROTTLE_RATE_RELEASES_API", "60/min"),
        "releases_publish": os.getenv("THROTTLE_RATE_RELEASES_PUBLISH", "30/min"),
    },
    # Retorna JSON por padrão (remove a interface web do DRF em produção)
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
}
