"""Walt Medeiros draws Rats and Chickens panels (artist role).

Script/storyline orchestration lives on ``RatsAndChickensCreator``.
Legacy write helpers below remain as thin delegates for older callers/tests.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, Optional

from app.agent_kit.agents.artists.base_artist import BaseArtist
from app.agent_kit.agents.comic_creators.schemas import (
    ComicDraft,
    ComicPanel,
    ComicStrip,
    RatsAndChickensStrip,
    StorylinePlan,
)
from app.agent_kit.utility_classes.openai_image_query import OpenAIImageQuery
from app.agent_kit.utility_classes.xai_image_query import XAIImageQuery
from app.data.enum_classes import TextLLMProvider

STRIP_NAME = "Rats and Chickens"
SETTING = (
    "the shared backyard of a three-family house in Fall River, Massachusetts — "
    "clotheslines, a sagging fence, triple-decker porches overhead, "
    "gravel and crabgrass, a rusted grill, mill-city sky"
)

# Re-exports for older imports (tests, comics helpers during migration).
__all__ = [
    "STRIP_NAME",
    "SETTING",
    "ComicPanel",
    "RatsAndChickensStrip",
    "ComicStrip",
    "StorylinePlan",
    "ComicDraft",
    "WaltMedeiros",
]


class WaltMedeiros(BaseArtist):
    """Walt Medeiros draws the weekly strip Rats and Chickens."""

    FIRST_NAME = "Walt"
    LAST_NAME = "Medeiros"
    FULL_NAME = f"{FIRST_NAME} {LAST_NAME}"
    NAME = FULL_NAME
    SLANT = "satirical"
    STYLE = "sunday_watercolor"
    STRIP = STRIP_NAME

    FIXED_STYLE = (
        "Full-color Sunday newspaper comic, not black and white. "
        "Confident ink contour with loose watercolor washes that drift past the line, "
        "warm newsprint paper, seasonal outdoor light, lively squash-and-stretch poses. "
        "In the spirit of a classic American Sunday strip's line-and-wash energy "
        "(think Calvin and Hobbes' watercolor comic language) but wholly original: "
        "do not draw Calvin, Hobbes, a stuffed tiger, or Bill Watterson's characters. "
        "Rats and chickens are the only cast — mill-town New England faces, "
        "brick triple-deckers, sagging backyard fences, clotheslines, and civic satire "
        "played out in a scruffy shared yard. "
        "No photorealism, no 3D render, no manga, no grey wash. "
        "Color goes to the edge of the image on all sides."
    )

    def _creator(self):
        from app.agent_kit.agents.comic_creators.rats_and_chickens_creator import (
            RatsAndChickensCreator,
        )

        return RatsAndChickensCreator()

    def build_strip_from_anchors(self, anchor_lines: list[str]) -> ComicDraft:
        """Distill anchors into a storyline, then write the backyard strip."""
        return self._creator().draft(anchor_lines)

    def draft_from_events(
        self,
        events: list[str],
        *,
        from_id: int | None = None,
        from_slug: str | None = None,
    ) -> ComicDraft:
        """Single-source strip (legacy article fallback)."""
        return self._creator().draft_from_article(
            events, from_id=from_id, from_slug=from_slug
        )

    def extract_storyline(self, anchor_lines: list[str]) -> StorylinePlan:
        return self._creator().plan_storyline(anchor_lines)

    def write_strip_from_plan(self, plan: StorylinePlan) -> RatsAndChickensStrip:
        return self._creator().write_script(plan)

    def write_strip(self, events: list[str]) -> RatsAndChickensStrip:
        return self._creator().draft_from_article(events).strip

    def _llm_raw(self, system: str, user: str) -> str:
        return self._creator()._llm_raw(system, user)

    def _parse_storyline_plan(self, raw: str) -> StorylinePlan | None:
        return self._creator()._parse_storyline_plan(raw)

    def _parse_strip(self, raw: str) -> RatsAndChickensStrip | None:
        return self._creator()._parse_strip(raw)

    def _parse_panels(self, raw_panels) -> list[ComicPanel]:
        return self._creator()._parse_panels(raw_panels)

    def _parse_json_dict(self, raw: str) -> dict | None:
        return self._creator()._parse_json_dict(raw)

    def generate_panel_image(
        self,
        *,
        title: str,
        scene: str,
        panel_number: int,
        panel_total: int,
        model: str = "gpt-image-2.6-flare",
    ) -> Dict[str, Any]:
        """Draw one pane from the strip."""
        personality = self.get_personality()
        scene_text = (scene or "").strip()[:300]
        medium = "watercolor"
        aesthetic = "sunday_strip"
        full_prompt = (
            f"Draw panel {panel_number} of {panel_total} for the Sunday comic strip "
            f"{STRIP_NAME}. Episode: {title}. "
            f"{scene_text}. "
            f"One pane only — a single moment from a newspaper comic, "
            f"original rats and chickens in {SETTING}. "
            f"Leave the upper third as open sky or empty wash for lettering. "
            f"Characters stay in the lower two thirds. "
            f"Do not draw any text, words, captions, titles, signatures, "
            f"or speech or thought balloons. "
            f"Hand-drawn line and watercolor, readable silhouettes, expressive poses. "
            f"Warm, playful, pointed — not cruel. No gore. "
            f"STYLE: {self.FIXED_STYLE}"
        )

        if model == "grok-imagine-image":
            image_query = XAIImageQuery()
        else:
            image_query = OpenAIImageQuery()

        try:
            response = image_query.generate_image(
                prompt=full_prompt,
                medium=medium,
                aesthetic=aesthetic,
                model=model,
            )
            if "error" in response:
                return {"image_url": None, "error": response["error"], "model": model}
            return {
                "image_url": response.get("image_url"),
                "prompt_used": full_prompt,
                "snippet": scene_text,
                "artist": personality["name"],
                "medium": medium,
                "aesthetic": aesthetic,
                "style": self.STYLE,
                "model": model,
            }
        except Exception as e:
            return {
                "image_url": None,
                "error": f"Failed to generate image: {str(e)}",
                "model": model,
            }

    def generate_image(
        self,
        title: str,
        bullet_points: str = "",
        model: str = "gpt-image-2.6-flare",
        snippet_provider: Optional[TextLLMProvider] = None,
        snippet_model: Optional[Enum] = None,
    ) -> Dict[str, Any]:
        """Draw the first panel (legacy single-image callers)."""
        del snippet_provider, snippet_model
        return self.generate_panel_image(
            title=title,
            scene=bullet_points,
            panel_number=1,
            panel_total=1,
            model=model,
        )
