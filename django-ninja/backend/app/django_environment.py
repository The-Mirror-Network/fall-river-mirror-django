"""Resolve and stamp ``DJANGO_ENVIRONMENT`` for pipeline debug logs / prefixes.

Allowed values: ``dev``, ``staging``, ``prod``, ``test``. Unset or invalid
values resolve to ``unknown`` (never silently default to ``dev``).
"""

from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

ALLOWED_ENVIRONMENTS = frozenset({"dev", "staging", "prod", "test"})
UNKNOWN_ENVIRONMENT = "unknown"


def resolve_django_environment(raw: Optional[str] = None) -> str:
    """Normalize a raw env string; return an allowed value or ``unknown``."""
    if raw is None:
        value = (os.environ.get("DJANGO_ENVIRONMENT") or "").strip().lower()
    else:
        value = str(raw).strip().lower()
    if value in ALLOWED_ENVIRONMENTS:
        return value
    return UNKNOWN_ENVIRONMENT


def warn_invalid_django_environment(raw: Optional[str]) -> None:
    """Log once when the raw value is unset or not in the allow-list."""
    text = "" if raw is None else str(raw).strip()
    if not text:
        logger.warning(
            "DJANGO_ENVIRONMENT is unset; using %r "
            "(allowed: %s)",
            UNKNOWN_ENVIRONMENT,
            ", ".join(sorted(ALLOWED_ENVIRONMENTS)),
        )
        return
    if text.lower() not in ALLOWED_ENVIRONMENTS:
        logger.warning(
            "DJANGO_ENVIRONMENT=%r is invalid; using %r "
            "(allowed: %s)",
            text,
            UNKNOWN_ENVIRONMENT,
            ", ".join(sorted(ALLOWED_ENVIRONMENTS)),
        )


def get_django_environment() -> str:
    """Return the active environment from Django settings, else the process env."""
    try:
        from django.conf import settings

        if getattr(settings, "configured", False):
            value = getattr(settings, "DJANGO_ENVIRONMENT", None)
            if value is not None and str(value).strip():
                return resolve_django_environment(str(value))
    except Exception:  # noqa: BLE001
        pass
    return resolve_django_environment(os.environ.get("DJANGO_ENVIRONMENT"))


def default_pipeline_environment() -> str:
    """Model field default: current settings environment, else ``unknown``."""
    return get_django_environment()


def pipeline_log_prefix(*, youtube_id: Optional[str] = None) -> str:
    """Build ``[<env>]`` plus optional ``[yt=<id>]`` for log lines."""
    parts = [f"[{get_django_environment()}]"]
    yt = (youtube_id or "").strip()
    if yt:
        parts.append(f"[yt={yt}]")
    return " ".join(parts)
