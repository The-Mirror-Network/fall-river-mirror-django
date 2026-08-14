"""Resolve the active category taxonomy from CATEGORY_TAXONOMY."""

from __future__ import annotations

import os
from functools import lru_cache

from app.data.taxonomies.base import CategoryTaxonomy
from app.data.taxonomies import fall_river

_REGISTRY: dict[str, CategoryTaxonomy] = {
    fall_river.TAXONOMY.id: fall_river.TAXONOMY,
}

DEFAULT_TAXONOMY_ID = "fall_river"
ENV_VAR = "CATEGORY_TAXONOMY"


@lru_cache(maxsize=1)
def get_category_taxonomy() -> CategoryTaxonomy:
    """Return the taxonomy pack for this deployment."""
    pack_id = (os.environ.get(ENV_VAR) or DEFAULT_TAXONOMY_ID).strip().lower()
    try:
        return _REGISTRY[pack_id]
    except KeyError as exc:
        known = ", ".join(sorted(_REGISTRY))
        raise ValueError(
            f"Unknown {ENV_VAR}={pack_id!r}. Known packs: {known}"
        ) from exc


def category_list_for_prompt() -> str:
    """Markdown bullet list of active taxonomy names for extractor prompts."""
    return get_category_taxonomy().as_prompt_list()


def get_category_enum():
    """str Enum of active taxonomy values for structured LLM output."""
    return get_category_taxonomy().as_enum()


# Back-compat aliases used during the committee → category transition.
def get_committee_taxonomy() -> CategoryTaxonomy:
    return get_category_taxonomy()


def committee_list_for_prompt() -> str:
    return category_list_for_prompt()
