"""Bootstrap Django ORM so the pipeline ``app`` package can use Postgres models.

Call :func:`ensure_django` once before importing ``api.models`` or opening a
Postgres-backed database. This file lives in ``django-ninja/backend/app/data``.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_SETUP_DONE = False


def django_backend_path() -> Path:
    """Return ``django-ninja/backend`` (parent of the ``app`` package)."""
    return Path(__file__).resolve().parents[2]


def ensure_django() -> None:
    """Configure ``DJANGO_SETTINGS_MODULE`` and call ``django.setup()`` once."""
    global _SETUP_DONE
    if _SETUP_DONE:
        return

    try:
        from django.apps import apps

        if apps.ready:
            _SETUP_DONE = True
            return
    except Exception:
        pass

    backend = django_backend_path()
    backend_str = str(backend)
    if backend_str not in sys.path:
        sys.path.insert(0, backend_str)

    # ORM-only settings — avoid django-ninja HTTP deps (corsheaders, admin, …)
    os.environ.setdefault(
        "DJANGO_SETTINGS_MODULE", "app.data.pipeline_django_settings"
    )
    # FastAPI/uvicorn may import this under an async loop; pipeline routes are
    # mostly sync DB calls. Safe here because we own the process.
    os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

    import django

    django.setup()
    _SETUP_DONE = True
    logger.info("Django ORM ready (settings=%s)", os.environ["DJANGO_SETTINGS_MODULE"])
