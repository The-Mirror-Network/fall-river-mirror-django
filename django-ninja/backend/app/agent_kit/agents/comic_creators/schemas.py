"""Shared comic strip dataclasses (moved out of WaltMedeiros)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ComicPanel:
    speaker: str
    dialog: str
    scene: str
    bubble: str = "speech"


@dataclass(frozen=True)
class ComicStrip:
    """One week's invented strip — series-agnostic shape."""

    title: str
    panels: tuple[ComicPanel, ...]
    series_name: str = ""

    @property
    def caption(self) -> str:
        return "\n".join(f"{panel.speaker}: {panel.dialog}" for panel in self.panels)

    @property
    def scene(self) -> str:
        return self.panels[0].scene if self.panels else ""

    def headline(self) -> str:
        series = (self.series_name or "").strip()
        episode = (self.title or "").strip()
        if not episode:
            return series or "Comic"
        if series and episode.lower().startswith(series.lower()):
            return episode
        if series:
            return f"{series}: {episode}"
        return episode


@dataclass(frozen=True)
class RatsAndChickensStrip(ComicStrip):
    """Rats and Chickens strip — defaults series_name for legacy callers."""

    series_name: str = "Rats and Chickens"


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
    """Scripted strip plus metadata for audit and later reference."""

    strip: ComicStrip
    meta: dict[str, object]
