"""Django test client with pipeline dependencies replaced."""

import os
from contextlib import contextmanager
from unittest.mock import patch

os.environ.setdefault("APP_DB", "sqlite")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


def _ensure_django():
    import django
    from django.apps import apps

    if not apps.ready:
        django.setup()


@contextmanager
def django_client_with_deps(deps):
    """Yield a Django test client whose Ninja handlers receive ``deps``."""
    _ensure_django()
    from django.test import Client

    with patch("api.ops.bridge.deps", return_value=deps):
        yield Client(raise_request_exception=False)
