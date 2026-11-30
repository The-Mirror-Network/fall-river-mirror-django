"""Minimal Django settings for FastAPI → Postgres (ORM only, no HTTP stack)."""

import os

from app.django_environment import (
    resolve_django_environment,
    warn_invalid_django_environment,
)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "api",
]

MIDDLEWARE = []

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

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_I18N = False
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Deployment environment tag (same allow-list as config.settings).
_raw_django_environment = os.environ.get("DJANGO_ENVIRONMENT")
DJANGO_ENVIRONMENT = resolve_django_environment(_raw_django_environment)
warn_invalid_django_environment(_raw_django_environment)

# Per-video pipeline debug logs (writers also read these from os.environ).
PIPELINE_LOG_BACKEND = os.environ.get("PIPELINE_LOG_BACKEND", "files")
PIPELINE_LOG_PAYLOAD_RETENTION_DAYS = int(
    os.environ.get("PIPELINE_LOG_PAYLOAD_RETENTION_DAYS", "30")
)
PIPELINE_LOG_PAYLOAD_MAX_BYTES = int(
    os.environ.get("PIPELINE_LOG_PAYLOAD_MAX_BYTES", str(8 * 1024 * 1024))
)
