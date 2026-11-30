"""Test settings for Django tests with PostgreSQL + pgvector."""

import os
from .settings import *  # noqa

DJANGO_ENVIRONMENT = "test"

# Use PostgreSQL for tests (required for pgvector)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DJANGO_TEST_DB_NAME", "test_django_mirror"),
        "USER": os.environ.get("DJANGO_TEST_DB_USER", "django"),
        "PASSWORD": os.environ.get("DJANGO_TEST_DB_PASSWORD", "django"),
        "HOST": os.environ.get("DJANGO_TEST_DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("DJANGO_TEST_DB_PORT", "5432"),
    }
}

# Faster password hashing in tests
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Email to locmem for tests
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
