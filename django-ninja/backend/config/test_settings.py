"""Test settings for Django tests (uses SQLite).

pgvector's ``vector(...)`` column type and ``HnswIndex`` ``WITH (...)`` clause
are Postgres-only. Patch them for SQLite so ``manage.py test`` can migrate the
full ``api`` history in CI without a live Postgres.
"""

from .settings import *  # noqa

# Pipeline debug log / prune / API filters scope to this tag in tests.
DJANGO_ENVIRONMENT = "test"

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


def _patch_pgvector_for_sqlite() -> None:
    from pgvector.django import HnswIndex, VectorField

    _orig_db_type = VectorField.db_type

    def db_type(self, connection):  # type: ignore[no-untyped-def]
        if getattr(connection, "vendor", None) == "sqlite":
            return "text"
        return _orig_db_type(self, connection)

    VectorField.db_type = db_type  # type: ignore[method-assign]

    _orig_create_sql = HnswIndex.create_sql

    def create_sql(self, model, schema_editor, using="", **kwargs):  # type: ignore[no-untyped-def]
        if schema_editor.connection.vendor == "sqlite":
            return "SELECT 1"
        return _orig_create_sql(self, model, schema_editor, using=using, **kwargs)

    HnswIndex.create_sql = create_sql  # type: ignore[method-assign]


_patch_pgvector_for_sqlite()
