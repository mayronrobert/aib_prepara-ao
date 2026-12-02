"""Configurações do projeto AIB (ambiente de desenvolvimento / demonstração)."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ATENÇÃO: valores abaixo servem apenas para desenvolvimento.
SECRET_KEY = "dev-only-troque-esta-chave-em-producao"
DEBUG = True
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "aib_project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "aib_project.wsgi.application"
ASGI_APPLICATION = "aib_project.asgi.application"

# Banco de dados padrão (SQLite)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# A regra "mínimo de 8 caracteres, letras e números" é validada em core/forms.py.
AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "core:auth"
LOGIN_REDIRECT_URL = "core:dashboard"

# A foto chega em base64 no corpo do POST (~300 KB a 1 MB), então o limite padrão de 2,5 MB é ampliado.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# 2FA simulado: o código é "enviado" por e-mail no console do servidor.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "AIB <nao-responda@aib.local>"
# Em demonstração, o código também aparece na tela. Coloque False para ocultar.
AIB_DEMO_MOSTRAR_CODIGO = True
AIB_2FA_VALIDADE_SEGUNDOS = 10 * 60
AIB_2FA_MAX_TENTATIVAS = 5
# Idade máxima (minutos) aceita para o horário de captura da foto no envio.
AIB_FOTO_IDADE_MAXIMA_MIN = 30
