"""Test settings for Django tests (uses SQLite)."""

from .settings import *  # noqa

# Use SQLite for tests
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# Faster password hashing in tests
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Email to locmem for tests
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
