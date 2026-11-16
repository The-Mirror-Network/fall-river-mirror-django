"""Extractor endpoints — run anchor extraction over a stored transcript."""

from ninja.errors import HttpError

import logging
from typing import Any, Dict, Optional


from app.dependencies import AppDependencies
from app.data.enum_classes import (
    Extractor,
    GeminiModel,
    TextModel,
    resolve_gemini_text_model,
)

logger = logging.getLogger(__name__)


def extract_anchors(
    youtube_id: str,
    extractor: Extractor = Extractor.GEMMA_NYE,
    extractor_text_model: Optional[TextModel] = None,
    text_model: Optional[GeminiModel] = None,
    *,
    deps: AppDependencies,
) -> Dict[str, Any]:
    """Run a selected agent extractor over a stored transcript."""
    pipeline = deps.pipeline_service
    if not pipeline:
        raise HttpError(status.HTTP_503_SERVICE_UNAVAILABLE, "Pipeline service not available")

    try:
        resolved_model = resolve_gemini_text_model(
            extractor_text_model,
            field_name="extractor_text_model",
        )
    except ValueError as e:
        raise HttpError(400, str(e))
    if text_model is not None:
        raise HttpError(400, (
                "The query param 'text_model' is no longer supported on /extract/anchors/{youtube_id}. "
                "Use 'extractor_text_model' instead."
            ))

    result = pipeline.run_extract_anchors(
        youtube_id,
        extractor=extractor,
        text_model=resolved_model,
    )

    if not result.get("success"):
        error_code = result.get("error")
        if error_code == "transcript_not_found":
            raise HttpError(404, result.get("message")
                or f"No transcript found for youtube_id={youtube_id}")
        if error_code == "unknown_extractor":
            raise HttpError(400, result.get("message") or error_code)

    return result
