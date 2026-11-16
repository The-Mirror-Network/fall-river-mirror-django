"""Editor endpoints: fact-check articles.

Spell-check belongs to Gemma Nye's extractor pipeline (pass 4) now —
articles are written from spelling-clean anchors, so a post-hoc article
spell-check editor is no longer part of the system.
"""

from ninja.errors import HttpError

import logging
from typing import Any, Dict


from app.dependencies import AppDependencies
from app.data.enum_classes import TextLLMProvider
from app.agent_kit.agents.editors import FactCheckerAgent
from app.agent_kit.agents.editors.fact_checker_agent import (
    ARTICLE_NOT_FOUND_FOR_YOUTUBE_ID_MESSAGE,
)

logger = logging.getLogger(__name__)


def fact_check_article_by_youtube(
    youtube_id: str,
    provider: TextLLMProvider = TextLLMProvider.XAI,
    *,
    deps: AppDependencies,
) -> Dict[str, Any]:
    """Return a JSON fact-check report for a human editor (read-only; no database updates).

    Query ``provider``: ``xai`` (default) or ``anthropic``. Requires ``XAI_API_KEY`` + ``XAI_MODEL``
    for xAI, or ``ANTHROPIC_API_KEY`` (+ optional ``ANTHROPIC_MODEL``) for Anthropic. Response
    includes ``provider`` and ``model`` echoing the backend and model id used.
    """
    logger.info(
        "Fact-check requested for youtube_id=%s provider=%s",
        youtube_id,
        provider.value,
    )
    db = deps.database
    if not db:
        raise HttpError(500, "Database not available")
    agent = FactCheckerAgent(db, provider=provider)
    result = agent.fact_check_by_youtube_id(youtube_id)
    if not result["success"] and result.get("message") == ARTICLE_NOT_FOUND_FOR_YOUTUBE_ID_MESSAGE:
        raise HttpError(404, f"No article found for YouTube id {result.get('youtube_id', youtube_id)!r}")
    if not result["success"] and result.get("message") == "YouTube id is required":
        raise HttpError(400, "YouTube id is required")
    logger.info(
        "Fact-check finished for youtube_id=%s provider=%s model=%s success=%s message=%s",
        youtube_id,
        result.get("provider"),
        result.get("model"),
        result.get("success"),
        result.get("message", "ok"),
    )
    return result
