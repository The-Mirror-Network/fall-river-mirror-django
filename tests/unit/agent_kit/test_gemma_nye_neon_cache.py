"""GemmaNye skips explicit Gemini caches on Gemini 4 Neon."""

from unittest.mock import MagicMock

import pytest

from app.agent_kit.agents.extractors.gemma_nye import GemmaNye
from app.data.enum_classes import GeminiModel


def _ok_pass(data: dict) -> dict:
    return {
        "provider": "gemini",
        "model": "gemini-4-neon",
        "run_id": "run",
        "success": True,
        "message": "ok",
        "data": data,
    }


@pytest.mark.unit
def test_neon_extraction_skips_explicit_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    extractor = GemmaNye()
    create_cache = MagicMock(return_value="cachedContents/should-not-run")
    monkeypatch.setattr(extractor, "_create_extraction_cache", create_cache)
    monkeypatch.setattr(extractor, "_delete_extraction_cache", MagicMock())

    anchor = {
        "timestamp_string": "00:10",
        "anchor_text": "Council voted on the budget.",
        "fact_check_note": "",
    }
    monkeypatch.setattr(
        extractor,
        "_pass_extract",
        MagicMock(
            side_effect=[
                _ok_pass({"factual_anchor_items": [anchor]}),
                _ok_pass({"factual_anchor_items": []}),
            ]
        ),
    )
    monkeypatch.setattr(
        extractor,
        "_pass_fact_check",
        MagicMock(
            return_value=_ok_pass(
                {"factual_anchor_items": [anchor], "fact_check_audit": []}
            )
        ),
    )
    monkeypatch.setattr(
        extractor,
        "_pass_bullets_and_committee",
        MagicMock(
            return_value=_ok_pass(
                {
                    "executive_summary_bullets": ["Budget vote"],
                    "primary_category": "City Council",
                }
            )
        ),
    )
    monkeypatch.setattr(
        extractor,
        "_pass_spell_check",
        MagicMock(
            return_value=_ok_pass(
                {
                    "factual_anchor_items": [anchor],
                    "executive_summary_bullets": ["Budget vote"],
                    "spelling_corrections": [],
                }
            )
        ),
    )

    result = extractor.extract(
        transcript="short meeting transcript",
        youtube_video_id="dQw4w9WgXcQ",
        meeting_date="2026-12-01",
    )

    assert result["success"] is True
    create_cache.assert_not_called()
    assert extractor._pass_extract.call_args_list[0].args[0] is None


@pytest.mark.unit
def test_flash_override_still_uses_explicit_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extractor = GemmaNye()
    create_cache = MagicMock(return_value="cachedContents/flash-cache")
    monkeypatch.setattr(extractor, "_create_extraction_cache", create_cache)
    monkeypatch.setattr(extractor, "_delete_extraction_cache", MagicMock())
    monkeypatch.setattr(
        extractor,
        "_pass_extract",
        MagicMock(return_value={"success": False, "message": "stop early", "data": None}),
    )

    result = extractor.extract(
        transcript="long enough transcript for flash caching",
        youtube_video_id="dQw4w9WgXcQ",
        meeting_date="2026-12-01",
        model=GeminiModel.GEMINI_3_5_FLASH_LITE,
    )

    assert result["success"] is False
    create_cache.assert_called_once()
