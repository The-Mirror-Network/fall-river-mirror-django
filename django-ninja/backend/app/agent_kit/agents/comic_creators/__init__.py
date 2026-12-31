"""Comic creator role registry (lazy imports to avoid artist↔creator cycles)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Type

from app.data.enum_classes import ComicCreator

if TYPE_CHECKING:
    from app.agent_kit.agents.comic_creators.base_comic_creator import BaseComicCreator

# Populated on first get_comic_creator() call.
COMIC_CREATOR_CLASSES: dict[ComicCreator, Type["BaseComicCreator"]] = {}

_SLUG_TO_ENUM: dict[str, ComicCreator] = {
    "rats-and-chickens": ComicCreator.RATS_AND_CHICKENS,
    ComicCreator.RATS_AND_CHICKENS.value.lower(): ComicCreator.RATS_AND_CHICKENS,
}


def _ensure_registry() -> None:
    if COMIC_CREATOR_CLASSES:
        return
    from app.agent_kit.agents.comic_creators.rats_and_chickens_creator import (
        RatsAndChickensCreator,
    )

    COMIC_CREATOR_CLASSES[ComicCreator.RATS_AND_CHICKENS] = RatsAndChickensCreator


def get_comic_creator(series_slug_or_enum: str | ComicCreator):
    """Resolve a series slug or ComicCreator enum to a singleton creator instance."""
    _ensure_registry()
    if isinstance(series_slug_or_enum, ComicCreator):
        enum_value = series_slug_or_enum
    else:
        key = (series_slug_or_enum or "").strip().lower()
        enum_value = _SLUG_TO_ENUM.get(key)
        if enum_value is None:
            for member in ComicCreator:
                if member.value.lower() == key or member.name.lower() == key:
                    enum_value = member
                    break
        if enum_value is None:
            raise KeyError(f"Unknown comic creator: {series_slug_or_enum!r}")
    cls = COMIC_CREATOR_CLASSES.get(enum_value)
    if cls is None:
        raise KeyError(f"No creator class registered for {enum_value!r}")
    return cls()


def __getattr__(name: str):
    # Lazy re-exports for `from app.agent_kit.agents.comic_creators import X`.
    if name in {
        "BaseComicCreator",
        "ComicGenerationError",
    }:
        from app.agent_kit.agents.comic_creators import base_comic_creator as mod

        return getattr(mod, name)
    if name in {
        "ComicDraft",
        "ComicPanel",
        "ComicStrip",
        "RatsAndChickensStrip",
        "StorylinePlan",
    }:
        from app.agent_kit.agents.comic_creators import schemas as mod

        return getattr(mod, name)
    if name == "RatsAndChickensCreator":
        from app.agent_kit.agents.comic_creators.rats_and_chickens_creator import (
            RatsAndChickensCreator,
        )

        return RatsAndChickensCreator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "BaseComicCreator",
    "COMIC_CREATOR_CLASSES",
    "ComicDraft",
    "ComicGenerationError",
    "ComicPanel",
    "ComicStrip",
    "RatsAndChickensCreator",
    "RatsAndChickensStrip",
    "StorylinePlan",
    "get_comic_creator",
]
