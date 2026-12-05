"""Rats and Chickens comic creator — Walt Medeiros byline."""

from __future__ import annotations

from typing import Any, ClassVar

from app.agent_kit.agents.artists.walt_medeiros import WaltMedeiros
from app.agent_kit.agents.comic_creators.base_comic_creator import (
    BaseComicCreator,
    ComicGenerationError,
)
from app.agent_kit.agents.comic_creators.schemas import ComicDraft, ComicStrip


class RatsAndChickensCreator(BaseComicCreator):
    """Walt Medeiros as comic creator; WaltMedeiros(BaseArtist) still draws."""

    FIRST_NAME = "Walt"
    LAST_NAME = "Medeiros"
    FULL_NAME = f"{FIRST_NAME} {LAST_NAME}"
    NAME = FULL_NAME
    SLANT = "satirical"
    STYLE = "sunday_strip"

    SERIES_SLUG: ClassVar[str] = "rats-and-chickens"
    SERIES_NAME: ClassVar[str] = "Rats and Chickens"
    PANEL_COUNT: ClassVar[int] = 4
    ARTIST = WaltMedeiros

    def source_lines(self, **source: Any) -> list[str]:
        """Service layer supplies lines; keep hook for series overrides."""
        lines = source.get("lines") or source.get("anchors") or source.get("events") or []
        return [str(line).strip() for line in lines if str(line or "").strip()]

    def draft_from_article(
        self,
        events: list[str],
        *,
        from_id: int | None = None,
        from_slug: str | None = None,
    ) -> ComicDraft:
        """Legacy single-article path (LEGACY_WRITE_SYSTEM)."""
        lines = [line.strip() for line in events if (line or "").strip()]
        if not lines:
            raise ComicGenerationError(
                f"{self.SERIES_NAME} needs at least one event from the week."
            )
        raw = self._llm_raw(
            self.get_system_instruction("legacy_script"),
            self._render_user_prompt("legacy_script", events="\n- ".join(lines)),
        )
        strip = self._parse_strip(str(raw))
        if strip is None:
            raise ComicGenerationError(
                f"{self.SERIES_NAME} writer did not return a usable strip."
            )
        meta: dict[str, object] = {
            "source": "article",
            "from_id": from_id,
            "from_slug": from_slug,
            "events": lines,
        }
        return ComicDraft(strip=strip, meta=meta)

    def write_script(self, plan, *, feedback: str | None = None, previous: ComicStrip | None = None):
        """Rats and Chickens keeps the base script path (thought balloon, 80-char dialog)."""
        return super().write_script(plan, feedback=feedback, previous=previous)
