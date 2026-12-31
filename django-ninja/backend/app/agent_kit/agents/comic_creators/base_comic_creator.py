"""Base class for comic creators — script + storyline orchestration."""

from __future__ import annotations

import json
import logging
import os
import re
from abc import abstractmethod
from datetime import datetime, timezone
from typing import Any, ClassVar, Dict, Optional, Sequence, TYPE_CHECKING

from fastapi.responses import JSONResponse

from app.agent_kit.agents.base_creator import BaseCreator
from app.agent_kit.agents.comic_creators.schemas import (
    ComicDraft,
    ComicPanel,
    ComicStrip,
    StorylinePlan,
)
from app.agent_kit.utility_classes import run_logging
from app.agent_kit.utility_classes.llm_text_query import LLMTextQuery, ModelEnum
from app.data.enum_classes import ImageModel, TextLLMProvider

if TYPE_CHECKING:
    from app.agent_kit.agents.artists.base_artist import BaseArtist

logger = logging.getLogger(__name__)

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


class ComicGenerationError(RuntimeError):
    """Raised when a comic creator step fails (LLM/parse)."""


class BaseComicCreator(BaseCreator):
    """Comic creator role: series bible, storyline/script steps, art delegation."""

    CONTEXT_FILES_ROLE: ClassVar[Optional[str]] = "comic_creators"

    SERIES_SLUG: ClassVar[str]
    SERIES_NAME: ClassVar[str]
    PANEL_COUNT: ClassVar[int] = 4
    ARTIST: ClassVar[type]  # type[BaseArtist]

    PROVIDER: ClassVar[TextLLMProvider] = TextLLMProvider.XAI
    MODEL: ClassVar[Optional[ModelEnum]] = None
    IMAGE_MODEL: ClassVar[ImageModel] = ImageModel.GPT_IMAGE_2_6_FLARE

    SYSTEM_INSTRUCTION_SUBDIR: ClassVar[str] = "system_instructions"
    SYSTEM_INSTRUCTION_FILENAME_SUFFIX: ClassVar[str] = "_system_instructions.md"
    USER_PROMPT_SUBDIR: ClassVar[str] = "user_prompts"
    USER_PROMPT_FILENAME_SUFFIX: ClassVar[str] = "_user_prompt.md"

    def get_personality(self) -> Dict[str, Any]:
        base = self.get_base_personality()
        base.update(
            {
                "series_slug": self.SERIES_SLUG,
                "series_name": self.SERIES_NAME,
                "panel_count": self.PANEL_COUNT,
            }
        )
        return base

    def get_full_profile(self) -> Dict[str, Any]:
        return {
            "name": self.FULL_NAME,
            "first_name": self.FIRST_NAME,
            "last_name": self.LAST_NAME,
            "bio": self.get_bio(),
            "description": self.get_description(),
            "slant": self.SLANT,
            "style": self.STYLE,
            "series_slug": self.SERIES_SLUG,
            "series_name": self.SERIES_NAME,
            "panel_count": self.PANEL_COUNT,
            "artist": getattr(self.ARTIST, "FULL_NAME", None),
        }

    def load_context(self, base_path: Optional[str] = None) -> str:
        """Load series bible plus optional cast file when present."""
        parts: list[str] = []
        bible = self._load_series_file("series", f"{self.SERIES_SLUG.replace('-', '_')}_bible.md")
        if bible:
            parts.append(bible)
        cast = self._load_cast_text()
        if cast:
            parts.append(cast)
        return "\n\n".join(parts)

    def _load_cast_text(self) -> str:
        return self._load_series_file(
            "characters", f"{self.SERIES_SLUG.replace('-', '_')}_cast.md"
        )

    def _load_series_file(self, subdir: str, filename: str) -> str:
        last_tried = ""
        for base in self._context_search_bases():
            path = os.path.join(base, subdir, filename)
            last_tried = path
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return f.read().strip()
            except FileNotFoundError:
                continue
            except OSError as e:
                logger.warning("%s: failed to read %s: %s", self.FULL_NAME, path, e)
                return ""
        if last_tried and subdir == "series":
            logger.warning("%s: series file not found at %s", self.FULL_NAME, last_tried)
        return ""

    def get_system_instruction(self, step: str) -> str:
        suffix = f"_{step}{self.SYSTEM_INSTRUCTION_FILENAME_SUFFIX}"
        return self._load_named_prompt(self.SYSTEM_INSTRUCTION_SUBDIR, suffix)

    def get_user_prompt_template(self, step: str) -> str:
        suffix = f"_{step}{self.USER_PROMPT_FILENAME_SUFFIX}"
        return self._load_named_prompt(self.USER_PROMPT_SUBDIR, suffix)

    def _load_named_prompt(self, subdir: str, filename_suffix: str) -> str:
        filename = (
            f"{self.FIRST_NAME.lower()}_{self.LAST_NAME.lower()}{filename_suffix}"
        )
        last_tried = ""
        for base in self._context_search_bases():
            path = os.path.join(base, subdir, filename)
            last_tried = path
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return f.read().strip()
            except FileNotFoundError:
                continue
            except OSError as e:
                logger.warning("%s: failed to read %s: %s", self.FULL_NAME, path, e)
                return ""
        if not last_tried:
            logger.warning(
                "%s: prompt lookup attempted but CONTEXT_FILES_ROLE is unset",
                self.FULL_NAME,
            )
            return ""
        logger.warning("%s: prompt file not found at %s", self.FULL_NAME, last_tried)
        return ""

    def _render_user_prompt(self, step: str, **kwargs: Any) -> str:
        template = self.get_user_prompt_template(step)
        for key, value in kwargs.items():
            placeholder = "{" + key + "}"
            rendered_value = "null" if value is None else str(value)
            template = template.replace(placeholder, rendered_value)
        return template

    def _llm_raw(self, system: str, user: str, *, model: Optional[ModelEnum] = None) -> str:
        llm = LLMTextQuery(
            provider=self.PROVIDER,
            model=model if model is not None else self.MODEL,
        )
        started_at = datetime.now(timezone.utc).isoformat()
        raw = llm.get_raw_response(system, user)
        if isinstance(raw, JSONResponse):
            raise ComicGenerationError(f"Could not reach the {self.SERIES_NAME} writer.")
        # Best-effort step log; keying uses comic-run-* when callers pass context later.
        try:
            run_logging.write_call_log(
                "comic-creator",
                "comic",
                "llm",
                started_at,
                {
                    "creator": self.FULL_NAME,
                    "series": self.SERIES_SLUG,
                    "system": system,
                    "user": user,
                    "raw": str(raw)[:4000],
                },
            )
        except Exception:  # noqa: BLE001
            logger.debug("%s: comic LLM log write failed", self.FULL_NAME, exc_info=True)
        return str(raw)

    @abstractmethod
    def source_lines(self, **source: Any) -> list[str]:
        """Hook for series-specific source gathering (usually unused; service supplies lines)."""

    def plan_storyline(self, lines: list[str]) -> StorylinePlan:
        cleaned = [line.strip() for line in lines if (line or "").strip()]
        if not cleaned:
            raise ComicGenerationError(
                f"{self.SERIES_NAME} needs anchors from the past week."
            )
        raw = self._llm_raw(
            self.get_system_instruction("storyline"),
            self._render_user_prompt("storyline", anchors="\n- ".join(cleaned)),
        )
        plan = self._parse_storyline_plan(str(raw))
        if plan is None:
            raise ComicGenerationError(
                f"{self.SERIES_NAME} could not build a storyline from anchors."
            )
        return plan

    def write_script(
        self,
        plan: StorylinePlan,
        *,
        feedback: str | None = None,
        previous: ComicStrip | None = None,
    ) -> ComicStrip:
        del feedback, previous  # base path ignores revise inputs; revise_script handles that
        storylines = "\n- ".join(plan.storylines) if plan.storylines else "(none)"
        raw = self._llm_raw(
            self.get_system_instruction("script"),
            self._render_user_prompt(
                "script",
                chosen=plan.chosen,
                tone=plan.tone,
                narrative=plan.narrative,
                storylines=storylines,
                cast=self._load_cast_text(),
            ),
        )
        strip = self._parse_strip(str(raw))
        if strip is None:
            raise ComicGenerationError(
                f"{self.SERIES_NAME} writer did not return a usable strip."
            )
        return strip

    def revise_script(
        self,
        strip: ComicStrip,
        feedback: str,
        panels: Sequence[int] | None = None,
    ) -> ComicStrip:
        focus = ""
        if panels:
            focus = ", ".join(str(i + 1) for i in panels)
        strip_json = json.dumps(
            {
                "title": strip.title,
                "panels": [
                    {
                        "speaker": p.speaker,
                        "dialog": p.dialog,
                        "bubble": p.bubble,
                        "scene": p.scene,
                    }
                    for p in strip.panels
                ],
            }
        )
        raw = self._llm_raw(
            self.get_system_instruction("revise"),
            self._render_user_prompt(
                "revise",
                feedback=(feedback or "").strip() or "(no feedback)",
                panels=focus,
                strip_json=strip_json,
                cast=self._load_cast_text(),
            ),
        )
        revised = self._parse_strip(str(raw))
        if revised is None:
            raise ComicGenerationError(
                f"{self.SERIES_NAME} revise did not return a usable strip."
            )
        return revised

    def draw_panel(
        self,
        strip: ComicStrip,
        index: int,
        *,
        image_model: str | None = None,
    ) -> Dict[str, Any]:
        if index < 0 or index >= len(strip.panels):
            return {"image_url": None, "error": f"Panel index {index} out of range."}
        panel = strip.panels[index]
        model = image_model or self.IMAGE_MODEL.value
        artist = self.ARTIST()
        return artist.generate_panel_image(
            title=strip.headline(),
            scene=panel.scene,
            panel_number=index + 1,
            panel_total=len(strip.panels) or self.PANEL_COUNT,
            model=model,
        )

    def draft(self, lines: list[str]) -> ComicDraft:
        plan = self.plan_storyline(lines)
        strip = self.write_script(plan)
        meta: dict[str, object] = {
            "source": "anchors",
            "anchor_line_count": len([ln for ln in lines if (ln or "").strip()]),
            "storyline": plan.to_dict(),
        }
        return ComicDraft(strip=strip, meta=meta)

    def _parse_json_dict(self, raw: str) -> dict | None:
        match = _JSON_BLOCK.search((raw or "").strip())
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None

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

    def _parse_strip(self, raw: str) -> ComicStrip | None:
        data = self._parse_json_dict(raw)
        if data is None:
            return None
        title = str(data.get("title") or "").strip()
        if not title:
            return None
        panels = self._parse_panels(data.get("panels"))
        if panels:
            return ComicStrip(
                title=title,
                panels=tuple(panels),
                series_name=self.SERIES_NAME,
            )
        caption = str(data.get("caption") or "").strip()
        scene = str(data.get("scene") or "").strip()
        if caption and scene:
            return self._strip_from_caption(title, caption, scene)
        return None

    def _strip_from_caption(
        self, title: str, caption: str, scene: str
    ) -> ComicStrip | None:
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
        if panels:
            return ComicStrip(
                title=title,
                panels=tuple(panels),
                series_name=self.SERIES_NAME,
            )
        return ComicStrip(
            title=title,
            panels=(
                ComicPanel(
                    speaker="Narrator",
                    dialog=caption[:80],
                    scene=scene[:220],
                    bubble="thought",
                ),
            ),
            series_name=self.SERIES_NAME,
        )
