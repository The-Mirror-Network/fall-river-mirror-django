"""Category taxonomy packs — pluggable per deployment via CATEGORY_TAXONOMY."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re


@dataclass(frozen=True)
class CategoryTaxonomy:
    """One site's allowed category labels (committees, podcast topics, etc.)."""

    id: str
    names: tuple[str, ...]
    aliases: dict[str, str] = field(default_factory=dict)
    catch_all: str = "Special Event"

    def as_prompt_list(self) -> str:
        return "\n".join(f"- {name}" for name in self.names)

    def as_enum(self) -> type[Enum]:
        """Build a str Enum for structured LLM output (values = display names)."""
        members: dict[str, str] = {}
        for name in self.names:
            key = _enum_key(name)
            if key in members:
                key = f"{key}_{len(members)}"
            members[key] = name
        return Enum(f"Category_{self.id}", members, type=str)  # type: ignore[return-value]

    def is_canonical(self, value: str) -> bool:
        return (value or "").strip() in self.names


def _enum_key(name: str) -> str:
    key = name.upper().replace("&", "AND")
    key = re.sub(r"[^A-Z0-9]+", "_", key)
    return key.strip("_") or "CATEGORY"
