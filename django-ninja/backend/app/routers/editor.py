"""Editor endpoints: fact-check articles.

Spell-check belongs to Gemma Nye's extractor pipeline (pass 4) now —
articles are written from spelling-clean anchors, so a post-hoc article
spell-check editor is no longer part of the system.
"""

import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status

from app.dependencies import AppDependencies
from app.data.enum_classes import TextLLMProvider
from app.agent_kit.agents.editors import FactCheckerAgent
from app.agent_kit.agents.editors.fact_checker_agent import (
    ARTICLE_NOT_FOUND_FOR_YOUTUBE_ID_MESSAGE,
)

router = APIRouter(prefix="/editor", tags=["editor"])
logger = logging.getLogger(__name__)


@router.post("/article/by-youtube/{youtube_id}/fact-check")
def fact_check_article_by_youtube(
    youtube_id: str,
    provider: TextLLMProvider = TextLLMProvider.XAI,
    deps: AppDependencies = Depends(AppDependencies),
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
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database not available",
        )
    agent = FactCheckerAgent(db, provider=provider)
    result = agent.fact_check_by_youtube_id(youtube_id)
    if not result["success"] and result.get("message") == ARTICLE_NOT_FOUND_FOR_YOUTUBE_ID_MESSAGE:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No article found for YouTube id {result.get('youtube_id', youtube_id)!r}",
        )
    if not result["success"] and result.get("message") == "YouTube id is required":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="YouTube id is required",
        )
    logger.info(
        "Fact-check finished for youtube_id=%s provider=%s model=%s success=%s message=%s",
        youtube_id,
        result.get("provider"),
        result.get("model"),
        result.get("success"),
        result.get("message", "ok"),
    )
    return result
