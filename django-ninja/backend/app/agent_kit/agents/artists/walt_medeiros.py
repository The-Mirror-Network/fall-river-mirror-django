from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import re
from typing import Any, Dict, Optional

from fastapi.responses import JSONResponse

from app.agent_kit.agents.artists.base_artist import BaseArtist
from app.agent_kit.utility_classes.llm_text_query import LLMTextQuery
from app.agent_kit.utility_classes.openai_image_query import OpenAIImageQuery
from app.agent_kit.utility_classes.xai_image_query import XAIImageQuery
from app.data.enum_classes import TextLLMProvider

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)

STRIP_NAME = "Rats and Chickens"
SETTING = (
    "the shared backyard of a three-family house in Fall River, Massachusetts — "
    "clotheslines, a sagging fence, triple-decker porches overhead, "
    "gravel and crabgrass, a rusted grill, mill-city sky"
)


@dataclass(frozen=True)
class ComicPanel:
    speaker: str
    dialog: str
    scene: str
    bubble: str = "speech"


@dataclass(frozen=True)
class RatsAndChickensStrip:
    """One week's invented backyard analog, not a copy of the news."""

    title: str
    panels: tuple[ComicPanel, ...]

    @property
    def caption(self) -> str:
        return "\n".join(f"{panel.speaker}: {panel.dialog}" for panel in self.panels)

    @property
    def scene(self) -> str:
        return self.panels[0].scene if self.panels else ""

    def headline(self) -> str:
        episode = (self.title or "").strip()
        if not episode:
            return STRIP_NAME
        if episode.lower().startswith(STRIP_NAME.lower()):
            return episode
        return f"{STRIP_NAME}: {episode}"


@dataclass(frozen=True)
class StorylinePlan:
    """A complete narrative distilled from civic anchors."""

    chosen: str
    narrative: str
    tone: str
    storylines: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "chosen": self.chosen,
            "narrative": self.narrative,
            "tone": self.tone,
            "storylines": list(self.storylines),
        }


@dataclass(frozen=True)
class ComicDraft:
    """Published strip plus metadata for audit and later reference."""

    strip: RatsAndChickensStrip
    meta: dict[str, object]


class WaltMedeiros(BaseArtist):
    """Walt Medeiros writes and draws the weekly strip Rats and Chickens."""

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

    EXTRACT_SYSTEM = (
        f"You are Walt Medeiros, planning an episode of {STRIP_NAME}. "
        "You receive factual anchors from Fall River civic meetings over the past week. "
        "Your job is to find the human patterns — budget fights, neighbor disputes, "
        "permits, safety worries, pride-of-place arguments — without copying names, "
        "quotes, or verbatim facts. "
        "Step 1: list 3 to 8 distinct storylines you see in the anchors. "
        "Step 2: pick ONE storyline OR blend two or three into ONE complete narrative "
        "with a clear beginning, middle, and end (setup, conflict, payoff). "
        "The narrative must stand alone — a reader should understand the whole arc. "
        "Return JSON only, no markdown. Keys: "
        "storylines (array of objects with title and summary strings), "
        "chosen (short name of the storyline you picked or blended), "
        "narrative (2 to 5 sentences — the full invented storyline), "
        "tone (goofy, thoughtful, or mixed — whether the payoff should land silly "
        "or make the reader think about the world around them)."
    )

    WRITE_SYSTEM = (
        f"You are Walt Medeiros. You write the Fall River Mirror weekly comic "
        f"strip {STRIP_NAME}. "
        f"SETTING: {SETTING}. "
        "Every character is a rat or a chicken standing in for people. "
        "You receive a complete invented storyline (already abstracted from civic news). "
        "Do NOT retell real meetings, name real officials, or copy anchor wording. "
        "Turn it into a classic 4-panel Sunday strip — setup, complication, turn, punchline. "
        "Each panel: one beat of the story, one speaker, one short line of dialog, "
        "a bubble type, and a visual scene a cartoonist could draw. "
        "bubble is speech (talking to someone) or thought (aside, realization, silent commentary). "
        "Use at least one thought balloon in the strip. "
        "Keep dialog short (under 80 characters per panel) so it fits in a balloon. "
        "Match the tone — goofy or thoughtful. "
        "Keep it pointed and local, not cruel. Do not name private citizens. "
        "Return JSON only, no markdown. Keys: "
        "title (short episode name, not the series name), "
        "panels (array of exactly 4 objects with speaker, dialog, bubble, scene — "
        "scene is the drawn moment only, no lettering, max 220 characters)."
    )

    LEGACY_WRITE_SYSTEM = (
        f"You are Walt Medeiros. You write the Fall River Mirror weekly comic "
        f"strip {STRIP_NAME}. "
        f"SETTING: {SETTING}. "
        "Given real events from the past week, invent a fictitious backyard story. "
        "Write a classic 4-panel Sunday strip: speaker, dialog, bubble, and drawable scene per panel. "
        "bubble is speech or thought. Dialog under 80 characters. Scene has no lettering. "
        "Return JSON only, no markdown. Keys: "
        "title (short episode name, not the series name), "
        "panels (array of exactly 4 objects with speaker, dialog, bubble, scene)."
    )

    def build_strip_from_anchors(self, anchor_lines: list[str]) -> ComicDraft:
        """Distill anchors into a storyline, then write the backyard strip."""
        lines = [line.strip() for line in anchor_lines if (line or "").strip()]
        plan = self.extract_storyline(lines)
        strip = self.write_strip_from_plan(plan)
        meta: dict[str, object] = {
            "source": "anchors",
            "anchor_line_count": len(lines),
            "storyline": plan.to_dict(),
        }
        return ComicDraft(strip=strip, meta=meta)

    def draft_from_events(
        self,
        events: list[str],
        *,
        from_id: int | None = None,
        from_slug: str | None = None,
    ) -> ComicDraft:
        """Single-source strip (legacy article fallback)."""
        lines = [line.strip() for line in events if (line or "").strip()]
        strip = self.write_strip(lines)
        meta: dict[str, object] = {
            "source": "article",
            "from_id": from_id,
            "from_slug": from_slug,
            "events": lines,
        }
        return ComicDraft(strip=strip, meta=meta)

    def extract_storyline(self, anchor_lines: list[str]) -> StorylinePlan:
        """Pull storylines from recent anchors and pick or blend one complete arc."""
        lines = [line.strip() for line in anchor_lines if (line or "").strip()]
        if not lines:
            raise ValueError("Rats and Chickens needs anchors from the past week.")
        raw = self._llm_raw(
            self.EXTRACT_SYSTEM,
            "Anchors from the past week:\n- " + "\n- ".join(lines),
        )
        plan = self._parse_storyline_plan(str(raw))
        if plan is None:
            raise ValueError("Rats and Chickens could not build a storyline from anchors.")
        return plan

    def write_strip_from_plan(self, plan: StorylinePlan) -> RatsAndChickensStrip:
        """Turn a complete storyline into caption + scene."""
        user = (
            f"Chosen storyline: {plan.chosen}\n"
            f"Tone: {plan.tone}\n\n"
            f"Complete narrative:\n{plan.narrative}"
        )
        if plan.storylines:
            user += "\n\nOther storylines considered:\n- " + "\n- ".join(plan.storylines)
        raw = self._llm_raw(self.WRITE_SYSTEM, user)
        strip = self._parse_strip(str(raw))
        if strip is None:
            raise ValueError("Rats and Chickens writer did not return a usable strip.")
        return strip

    def write_strip(self, events: list[str]) -> RatsAndChickensStrip:
        """Turn this week's facts into a fictitious backyard analog (single source)."""
        lines = [line.strip() for line in events if (line or "").strip()]
        if not lines:
            raise ValueError("Rats and Chickens needs at least one event from the week.")
        raw = self._llm_raw(
            self.LEGACY_WRITE_SYSTEM,
            "This week's events:\n- " + "\n- ".join(lines),
        )
        strip = self._parse_strip(str(raw))
        if strip is None:
            raise ValueError("Rats and Chickens writer did not return a usable strip.")
        return strip

    def _llm_raw(self, system: str, user: str) -> str:
        llm = LLMTextQuery(provider=TextLLMProvider.XAI)
        raw = llm.get_raw_response(system, user)
        if isinstance(raw, JSONResponse):
            raise ValueError("Could not reach the Rats and Chickens writer.")
        return str(raw)

    def _parse_storyline_plan(self, raw: str) -> StorylinePlan | None:
        data = self._parse_json_dict(raw)
        if data is None:
            return None
        chosen = str(data.get("chosen") or "").strip()
        narrative = str(data.get("narrative") or "").strip()
        tone = str(data.get("tone") or "mixed").strip().lower() or "mixed"
        if not (chosen and narrative):
            return None
        storylines: list[str] = []
        raw_lines = data.get("storylines")
        if isinstance(raw_lines, list):
            for item in raw_lines:
                if isinstance(item, dict):
                    title = str(item.get("title") or "").strip()
                    summary = str(item.get("summary") or "").strip()
                    if title and summary:
                        storylines.append(f"{title}: {summary}")
                    elif title:
                        storylines.append(title)
                elif isinstance(item, str) and item.strip():
                    storylines.append(item.strip())
        return StorylinePlan(
            chosen=chosen,
            narrative=narrative,
            tone=tone,
            storylines=tuple(storylines),
        )

    def _parse_strip(self, raw: str) -> RatsAndChickensStrip | None:
        data = self._parse_json_dict(raw)
        if data is None:
            return None
        title = str(data.get("title") or "").strip()
        if not title:
            return None
        panels = self._parse_panels(data.get("panels"))
        if panels:
            return RatsAndChickensStrip(title=title, panels=tuple(panels))
        caption = str(data.get("caption") or "").strip()
        scene = str(data.get("scene") or "").strip()
        if caption and scene:
            return self._strip_from_caption(title, caption, scene)
        return None

    def _parse_panels(self, raw_panels) -> list[ComicPanel]:
        if not isinstance(raw_panels, list):
            return []
        panels: list[ComicPanel] = []
        for item in raw_panels:
            if not isinstance(item, dict):
                continue
            speaker = str(item.get("speaker") or "").strip()
            dialog = str(item.get("dialog") or "").strip()
            scene = str(item.get("scene") or "").strip()
            bubble = str(item.get("bubble") or "speech").strip().lower()
            if bubble not in {"speech", "thought"}:
                bubble = "thought" if bubble in {"think", "thinks", "internal"} else "speech"
            if speaker and dialog and scene:
                panels.append(
                    ComicPanel(
                        speaker=speaker,
                        dialog=dialog[:80],
                        scene=scene[:220],
                        bubble=bubble,
                    )
                )
        return panels

    def _strip_from_caption(
        self, title: str, caption: str, scene: str
    ) -> RatsAndChickensStrip | None:
        lines = [line.strip() for line in re.split(r"\n+", caption) if line.strip()]
        panels: list[ComicPanel] = []
        for line in lines:
            if ":" not in line:
                continue
            speaker, dialog = line.split(":", 1)
            speaker = speaker.strip()
            dialog = dialog.strip()
            if speaker and dialog:
                panels.append(
                    ComicPanel(
                        speaker=speaker,
                        dialog=dialog[:80],
                        scene=scene[:220],
                        bubble="speech",
                    )
                )
        if len(panels) >= 2:
            return RatsAndChickensStrip(title=title, panels=tuple(panels))
        if panels:
            return RatsAndChickensStrip(title=title, panels=tuple(panels))
        return RatsAndChickensStrip(
            title=title,
            panels=(
                ComicPanel(
                    speaker="Narrator",
                    dialog=caption[:80],
                    scene=scene[:220],
                    bubble="thought",
                ),
            ),
        )

    def _parse_json_dict(self, raw: str) -> dict | None:
        match = _JSON_BLOCK.search((raw or "").strip())
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None

    def generate_panel_image(
        self,
        *,
        title: str,
        scene: str,
        panel_number: int,
        panel_total: int,
        model: str = "gpt-image-1",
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
                return {"image_url": None, "error": response["error"]}
            return {
                "image_url": response.get("image_url"),
                "prompt_used": full_prompt,
                "snippet": scene_text,
                "artist": personality["name"],
                "medium": medium,
                "aesthetic": aesthetic,
                "style": self.STYLE,
            }
        except Exception as e:
            return {"image_url": None, "error": f"Failed to generate image: {str(e)}"}

    def generate_image(
        self,
        title: str,
        bullet_points: str = "",
        model: str = "gpt-image-1",
        snippet_provider: Optional[TextLLMProvider] = None,
        snippet_model: Optional[Enum] = None,
    ) -> Dict[str, Any]:
        """Draw the first panel (legacy single-image callers)."""
        return self.generate_panel_image(
            title=title,
            scene=bullet_points,
            panel_number=1,
            panel_total=1,
            model=model,
        )
