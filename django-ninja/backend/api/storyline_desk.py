"""Service entry points for the storyline desk (API / MCP / pipeline)."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Sequence

from django.conf import settings

from api.models import StorylineDeskRun
from app.agent_kit.agents.storyline_desk.desk import StorylineDesk, desk_enabled

logger = logging.getLogger(__name__)


def run_storyline_desk(
    *,
    youtube_ids: Sequence[str] | None = None,
    since: date | None = None,
    limit: int | None = None,
    backfill: bool = False,
    dry_run: bool = False,
    trigger: str = StorylineDeskRun.Trigger.COMMAND,
    llm=None,
    force: bool = False,
) -> StorylineDeskRun | dict[str, Any]:
    """Run the desk. Pipeline trigger respects STORYLINE_DESK_ENABLED (unless force)."""
    if (
        trigger == StorylineDeskRun.Trigger.PIPELINE
        and not desk_enabled()
        and not force
    ):
        return {
            "skipped": True,
            "message": "STORYLINE_DESK_ENABLED is off",
        }
    desk = StorylineDesk(llm=llm, dry_run=dry_run)
    return desk.run(
        youtube_ids=youtube_ids,
        since=since,
        limit=limit,
        backfill=backfill,
        trigger=trigger,
    )


def parse_since(raw: str | None) -> date | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def desk_run_to_dict(run: StorylineDeskRun) -> dict[str, Any]:
    return {
        "id": run.pk,
        "trigger": run.trigger,
        "youtube_ids": list(run.youtube_ids or []),
        "anchors_considered": run.anchors_considered,
        "anchors_processed": run.anchors_processed,
        "llm_calls": run.llm_calls,
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "thinking_tokens": run.thinking_tokens,
        "embedding_calls": run.embedding_calls,
        "status": run.status,
        "error": run.error,
        "report": run.report or {},
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }
