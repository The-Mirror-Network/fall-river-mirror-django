"""Unit tests for channel-first pipeline target selection."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.data.create_database import Database
from app.services.pipeline_service import PipelineService


@pytest.fixture
def temp_database():
    db = Database(":memory:")
    yield db
    if db.is_connected:
        db.close()


def _seed_transcript(
    db: Database,
    youtube_id: str,
    *,
    with_article: bool = False,
) -> None:
    db.cursor.execute(
        "INSERT INTO transcripts (committee, youtube_id, content) VALUES (?, ?, ?)",
        ("test-committee", youtube_id, "transcript body"),
    )
    transcript_id = db.cursor.lastrowid
    if with_article:
        db.cursor.execute(
            "INSERT INTO journalists (full_name, first_name, last_name) VALUES (?, ?, ?)",
            ("Test Journalist", "Test", "Journalist"),
        )
        journalist_id = db.cursor.lastrowid
        db.cursor.execute(
            """
            INSERT INTO articles (
                committee, youtube_id, journalist_id, content, transcript_id,
                date, title
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "test-committee",
                youtube_id,
                journalist_id,
                "article body",
                transcript_id,
                "2026-01-01",
                "Title",
            ),
        )
    db.conn.commit()


@pytest.mark.asyncio
async def test_channel_first_p1_reuses_newest_transcript_without_article(temp_database):
    db = temp_database
    _seed_transcript(db, "newest", with_article=False)
    _seed_transcript(db, "older", with_article=False)

    service = PipelineService(db, MagicMock(), None, None)

    with patch(
        "app.services.pipeline_service.VideoQueueManager"
    ) as mock_vqm_cls:
        mock_vqm = AsyncMock()
        mock_vqm.__aenter__.return_value = mock_vqm
        mock_vqm.__aexit__.return_value = None
        mock_vqm.scrape_youtube_ids = AsyncMock(return_value=["newest", "older"])
        mock_vqm_cls.return_value = mock_vqm

        result = await service.run_channel_first_prepare(1, channel_url="https://example.com/channel")

    assert result["success"] is True
    assert result["target_youtube_ids"] == ["newest"]
    assert result["transcripts_reused"] == 1
    assert result["transcripts_fetched"] == 0
    assert result["results"][0]["status"] == "reused_transcript"


@pytest.mark.asyncio
async def test_channel_first_skips_transcript_with_article_then_p2_fetches(temp_database):
    db = temp_database
    _seed_transcript(db, "done", with_article=True)

    stub_mgr = MagicMock()
    stub_mgr.get_transcript.return_value = {
        "source": "YouTube Transcript API",
        "transcript": "fresh text",
    }

    service = PipelineService(db, stub_mgr, None, None)

    with patch(
        "app.services.pipeline_service.VideoQueueManager"
    ) as mock_vqm_cls:
        mock_vqm = AsyncMock()
        mock_vqm.__aenter__.return_value = mock_vqm
        mock_vqm.__aexit__.return_value = None
        mock_vqm.scrape_youtube_ids = AsyncMock(return_value=["done", "fresh"])
        mock_vqm._check_captions = MagicMock(return_value=True)
        mock_vqm_cls.return_value = mock_vqm

        with patch.object(service, "_is_unplayable_video_error", return_value=False):
            with patch("app.services.pipeline_service.time.sleep"):
                result = await service.run_channel_first_prepare(
                    1, channel_url="https://example.com/channel"
                )

    assert result["success"] is True
    assert result["target_youtube_ids"] == ["fresh"]
    assert result["transcripts_fetched"] == 1
    stub_mgr.get_transcript.assert_called_once_with("fresh", allow_whisper_fallback=True)
