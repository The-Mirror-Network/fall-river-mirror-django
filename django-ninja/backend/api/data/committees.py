"""Category lookup seed — sourced from the active CATEGORY_TAXONOMY pack.

Historically this file listed WordPress committee names. The Mirror API now
seeds ``content_categories`` from ``app.data.taxonomies`` so pipeline
classification and the Django lookup table stay aligned.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _ensure_app_on_path() -> None:
    """``app`` lives next to ``api`` in django-ninja/backend."""
    backend = Path(__file__).resolve().parents[2]
    backend_s = str(backend)
    if backend_s not in sys.path:
        sys.path.insert(0, backend_s)


def get_canonical_category_names() -> tuple[str, ...]:
    _ensure_app_on_path()
    from app.data.taxonomies.registry import get_category_taxonomy

    return get_category_taxonomy().names


# Eager snapshot for importers that expect a module-level tuple.
try:
    CANONICAL_CATEGORY_NAMES: tuple[str, ...] = get_canonical_category_names()
except Exception:  # pragma: no cover - fallback if app package unavailable
    CANONICAL_CATEGORY_NAMES = ()

# Back-compat for migrate_sqlite_to_postgres and older imports.
CANONICAL_COMMITTEE_NAMES = CANONICAL_CATEGORY_NAMES
