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

# --- CONFIGURAÇÃO DE PATHS ---
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR / "apps"))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# --- CONFIGURAÇÃO DE SEGURANÇA ---
SECRET_KEY = os.getenv("SECRET_KEY")
DEBUG = os.getenv("DEBUG", "False") == "True"

ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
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
    # Autenticação de dois fatores
    # "django_otp",
    # "django_otp.plugins.otp_static",
    # "django_otp.plugins.otp_totp",
    # "two_factor",
    # Aplicativos de terceiros
    "axes",
    'rest_framework',
    "storages",
    # Aplicativos locais
    "common",
    "clients",
    "licenses",
    "modules",
    "telemetry",
    "releases",
]

# --- CONFIGURAÇÃO DE MIDDLEWARE ---
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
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
                "common.context_processors.brand_theme",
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
TESTING = "test" in sys.argv
USE_MYSQL = os.getenv("USE_MYSQL", "False").lower() in ("true", "1", "yes")
TEST_USE_MYSQL = os.getenv("TEST_USE_MYSQL", "False").lower() in ("true", "1", "yes")

if USE_MYSQL and (not TESTING or TEST_USE_MYSQL):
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
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# --- CONFIGURAÇÃO DE TESTES ---
TEST_RUNNER = "common.test_runner.AppsDiscoverRunner"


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
]

# --- CONFIGURAÇÃO DE AUTHENTICATION BACKENDS ---
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# --- CONFIGURAÇÃO DE LOGIN E REDIRECT ---
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "common:dashboard"
LOGOUT_REDIRECT_URL = "login"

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
        if not DEBUG
        else "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
    # 2. Arquivos de Mídia (Uploads) - SFTP em produção ou FileSystem local em desenvolvimento
    "default": DEFAULT_FILE_STORAGE_CONFIG,
}

# --- CONFIGURAÇÃO DE SESSÕES ---
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

# --- CONFIGURAÇÃO DE SEGURANÇA ---
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # SECURE_SSL_REDIRECT = True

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

# --- CONFIGURAÇÕES DO DJANGO REST FRAMEWORK (API) ---
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'common.api_security.BearerLicenseAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'common.api_security.HasValidLicensePermission',
    ],
    # Retorna JSON por padrão (remove a interface web do DRF em produção)
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ]
}
