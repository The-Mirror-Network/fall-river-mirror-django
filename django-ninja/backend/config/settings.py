import os
from pathlib import Path

from api.rag_constants import DEFAULT_EMBEDDING_MODEL, EMBEDDING_DIMENSIONS
from app.django_environment import (
    resolve_django_environment,
    warn_invalid_django_environment,
)
from config.email_config import email_settings_from_env

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"

_allowed = os.environ.get("DJANGO_ALLOWED_HOSTS", "*")
ALLOWED_HOSTS = [h.strip() for h in _allowed.split(",") if h.strip()]

_csrf = os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "")
CSRF_TRUSTED_ORIGINS = [o.strip() for o in _csrf.split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "allauth",
    "allauth.account",
    "allauth.headless",
    "corsheaders",
    "api.apps.ApiConfig",
    "culture.apps.CultureConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DJANGO_DB_NAME", "django_mirror"),
        "USER": os.environ.get("DJANGO_DB_USER", "django"),
        "PASSWORD": os.environ.get("DJANGO_DB_PASSWORD", "django"),
        "HOST": os.environ.get("DJANGO_DB_HOST", "django-ninja-db"),
        "PORT": os.environ.get("DJANGO_DB_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
DATA_UPLOAD_MAX_MEMORY_SIZE = int(
    os.environ.get("DATA_UPLOAD_MAX_MEMORY_SIZE", str(50 * 1024 * 1024))
)
FILE_UPLOAD_MAX_MEMORY_SIZE = int(
    os.environ.get("FILE_UPLOAD_MAX_MEMORY_SIZE", str(8 * 1024 * 1024))
)

_cors = os.environ.get("DJANGO_CORS_ALLOWED_ORIGINS", "")
if _cors:
    CORS_ALLOWED_ORIGINS = [o.strip() for o in _cors.split(",") if o.strip()]
else:
    CORS_ALLOW_ALL_ORIGINS = DEBUG

# Typesense (article search). Host is `typesense` in Compose; 127.0.0.1 on the host.
TYPESENSE_HOST = os.environ.get("TYPESENSE_HOST", "127.0.0.1")
TYPESENSE_PORT = os.environ.get("TYPESENSE_PORT", "8108")
TYPESENSE_PROTOCOL = os.environ.get("TYPESENSE_PROTOCOL", "http")
TYPESENSE_API_KEY = os.environ.get("TYPESENSE_API_KEY", "")
TYPESENSE_ARTICLES_COLLECTION = os.environ.get(
    "TYPESENSE_ARTICLES_COLLECTION", "articles"
)

# Deployment environment tag (pipeline debug logs / log prefixes).
# Allowed: dev, staging, prod, test. Unset or invalid -> unknown (never "dev").
_raw_django_environment = os.environ.get("DJANGO_ENVIRONMENT")
DJANGO_ENVIRONMENT = resolve_django_environment(_raw_django_environment)
warn_invalid_django_environment(_raw_django_environment)

# Per-video pipeline debug logs (see run_logging.PIPELINE_LOG_BACKEND).
# Writers still read os.environ directly so they work under pipeline_django_settings.
PIPELINE_LOG_BACKEND = os.environ.get("PIPELINE_LOG_BACKEND", "files")
PIPELINE_LOG_PAYLOAD_RETENTION_DAYS = int(
    os.environ.get("PIPELINE_LOG_PAYLOAD_RETENTION_DAYS", "30")
)
PIPELINE_LOG_PAYLOAD_MAX_BYTES = int(
    os.environ.get("PIPELINE_LOG_PAYLOAD_MAX_BYTES", str(8 * 1024 * 1024))
)

# pgvector embeddings (OpenAI). Dimension must match VectorField(1536).
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
EMBEDDING_DIM = int(os.environ.get("EMBEDDING_DIM", str(EMBEDDING_DIMENSIONS)))
MEDIA_ROOT = Path(os.environ.get("DJANGO_MEDIA_ROOT", BASE_DIR / "media"))
MEDIA_URL = "/media/"
PDF_INGEST_DIR = Path(os.environ.get("PDF_INGEST_DIR", MEDIA_ROOT / "pdfs"))

# Reader OAuth (GitHub, Google, Apple, Facebook). Callbacks are /api/auth/<provider>/callback
# on OAUTH_PUBLIC_URL (the browser origin — Astro :4321 in local dev).
OAUTH_PUBLIC_URL = (
    os.environ.get("OAUTH_PUBLIC_URL")
    or os.environ.get("DJANGO_PUBLIC_URL")
    or "http://localhost:4321"
).rstrip("/")
OAUTH_GITHUB_CLIENT_ID = os.environ.get("OAUTH_GITHUB_CLIENT_ID", "")
OAUTH_GITHUB_CLIENT_SECRET = os.environ.get("OAUTH_GITHUB_CLIENT_SECRET", "")
OAUTH_GOOGLE_CLIENT_ID = os.environ.get("OAUTH_GOOGLE_CLIENT_ID", "")
OAUTH_GOOGLE_CLIENT_SECRET = os.environ.get("OAUTH_GOOGLE_CLIENT_SECRET", "")
OAUTH_FACEBOOK_CLIENT_ID = os.environ.get("OAUTH_FACEBOOK_CLIENT_ID", "")
OAUTH_FACEBOOK_CLIENT_SECRET = os.environ.get("OAUTH_FACEBOOK_CLIENT_SECRET", "")
OAUTH_APPLE_CLIENT_ID = os.environ.get("OAUTH_APPLE_CLIENT_ID", "")
OAUTH_APPLE_TEAM_ID = os.environ.get("OAUTH_APPLE_TEAM_ID", "")
OAUTH_APPLE_KEY_ID = os.environ.get("OAUTH_APPLE_KEY_ID", "")
_apple_key = os.environ.get("OAUTH_APPLE_PRIVATE_KEY", "").replace("\\n", "\n")
_apple_key_path = os.environ.get("OAUTH_APPLE_PRIVATE_KEY_PATH", "")
if not _apple_key and _apple_key_path:
    try:
        _apple_key = Path(_apple_key_path).read_text()
    except OSError:
        _apple_key = ""
OAUTH_APPLE_PRIVATE_KEY = _apple_key

# django.contrib.sites (required by allauth)
SITE_ID = 1

# django-allauth (email login by one-time code)
AUTHENTICATION_BACKENDS = [
    "api.auth_backends.EmailOrUsernameBackend",
    "api.auth_backends.SafeAllauthBackend",
]

ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*"]  # Email only, no password for readers
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_EMAIL_VERIFICATION = "optional"
ACCOUNT_LOGIN_BY_CODE_ENABLED = True
ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS = 3
ACCOUNT_LOGIN_BY_CODE_TIMEOUT = 180
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_RATE_LIMITS = {
    "login_failed": "5/5m/key",
    "request_code": "3/5m/ip",
}
ACCOUNT_ADAPTER = "api.allauth_adapter.AccountAdapter"

# 30-day sessions
SESSION_COOKIE_AGE = 2592000  # 30 days in seconds
SESSION_SAVE_EVERY_REQUEST = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_NAME = "frm_session"

# CSRF
CSRF_COOKIE_HTTPONLY = False  # JS needs to read it for headless fetch
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG
CSRF_USE_SESSIONS = False

# Proxy headers (Caddy / Tailscale Serve)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
_trusted_proxy_count = os.environ.get("ALLAUTH_TRUSTED_PROXY_COUNT", "")
if _trusted_proxy_count:
    try:
        ALLAUTH_TRUSTED_PROXY_COUNT = int(_trusted_proxy_count)
    except ValueError:
        pass

# Email. SMTP when EMAIL_HOST, EMAIL_HOST_USER, and EMAIL_HOST_PASSWORD are set.
# Otherwise one-time codes print in the API log. Tests force the locmem backend.
_email = email_settings_from_env(os.environ)
EMAIL_BACKEND = _email["EMAIL_BACKEND"]
EMAIL_HOST = _email["EMAIL_HOST"]
EMAIL_PORT = _email["EMAIL_PORT"]
EMAIL_HOST_USER = _email["EMAIL_HOST_USER"]
EMAIL_HOST_PASSWORD = _email["EMAIL_HOST_PASSWORD"]
EMAIL_USE_TLS = _email["EMAIL_USE_TLS"]
EMAIL_USE_SSL = _email["EMAIL_USE_SSL"]
DEFAULT_FROM_EMAIL = _email["DEFAULT_FROM_EMAIL"]
SERVER_EMAIL = _email["SERVER_EMAIL"]

# Image cache TTL (seconds) for VERSIONED image URLs (?v= param).
# Default: 1 year (31536000) for cache-busting versioned URLs.
# Unversioned URLs always get short cache (300s) regardless of this setting.
# Set to 0 in dev to disable long-lived caching for testing.
IMAGE_CACHE_MAX_AGE = int(os.environ.get("IMAGE_CACHE_MAX_AGE", str(365 * 24 * 60 * 60)))

# Public site origin (no trailing slash). Absolute comic preview URLs when set.
DJANGO_PUBLIC_URL = (os.environ.get("DJANGO_PUBLIC_URL") or "").rstrip("/")

# Comics HITL (optional; unset key means only staff session can call comic write APIs)
COMICS_SERVICE_KEY = os.environ.get("COMICS_SERVICE_KEY", "")
COMIC_PREVIEW_TOKEN_TTL_HOURS = int(os.environ.get("COMIC_PREVIEW_TOKEN_TTL_HOURS", "72"))
COMIC_IMAGE_MODEL = os.environ.get("COMIC_IMAGE_MODEL", "gpt-image-2.6-flare")

# MCP Streamable HTTP (/mcp). Comma-separated hosts; never use *.
# Defaults cover Tailscale MagicDNS + localhost (host and host:* forms added in code).
MCP_ALLOWED_HOSTS = os.environ.get(
    "MCP_ALLOWED_HOSTS",
    "django-mirror-dev.ferret-boa.ts.net,django-mirror.ferret-boa.ts.net,localhost,127.0.0.1",
)
# Optional browser Origins for MCP; empty means Origin check only when header present.
MCP_ALLOWED_ORIGINS = os.environ.get("MCP_ALLOWED_ORIGINS", "")

# Storyline desk (off by default until enabled on dev).
STORYLINE_DESK_ENABLED = os.environ.get("STORYLINE_DESK_ENABLED", "0") == "1"
STORYLINE_DESK_PROVIDER = os.environ.get("STORYLINE_DESK_PROVIDER", "gemini")
# Empty model → fall back to DEFAULT_MODEL_FOR_PROVIDER[GEMINI] at runtime
# (follows whichever cache-capable Gemini default the extractor PR lands).
STORYLINE_DESK_MODEL = os.environ.get("STORYLINE_DESK_MODEL", "").strip()
STORYLINE_DESK_THINKING_LEVEL = os.environ.get("STORYLINE_DESK_THINKING_LEVEL", "low")
STORYLINE_DORMANT_DAYS = int(os.environ.get("STORYLINE_DORMANT_DAYS", "30"))
STORYLINE_T_FLOOR = float(os.environ.get("STORYLINE_T_FLOOR", "0.45"))
STORYLINE_T_DUP = float(os.environ.get("STORYLINE_T_DUP", "0.95"))
STORYLINE_K_STORYLINES = int(os.environ.get("STORYLINE_K_STORYLINES", "5"))
STORYLINE_K_POOL = int(os.environ.get("STORYLINE_K_POOL", "5"))
STORYLINE_CONFIDENCE_FLOOR = float(os.environ.get("STORYLINE_CONFIDENCE_FLOOR", "0.5"))
