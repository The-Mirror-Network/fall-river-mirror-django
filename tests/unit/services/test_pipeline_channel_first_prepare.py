"""Unit tests for channel-first pipeline target selection."""

from unittest.mock import MagicMock, patch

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


def _patch_queue(scrape_ids):
    mock_vqm_cls = patch("app.services.pipeline_service.VideoQueueManager")
    mock_vqm_cls_obj = mock_vqm_cls.start()
    mock_vqm = MagicMock()
    mock_vqm.__enter__.return_value = mock_vqm
    mock_vqm.scrape_youtube_ids.return_value = scrape_ids
    mock_vqm._check_captions = MagicMock(return_value=True)
    mock_vqm_cls_obj.return_value = mock_vqm
    return mock_vqm_cls, mock_vqm_cls_obj


def test_channel_first_skips_existing_transcript_even_without_article(temp_database):
    db = temp_database
    _seed_transcript(db, "newest", with_article=False)

    service = PipelineService(db, MagicMock(), None, None)
    mock_cm, _ = _patch_queue(["newest"])
    try:
        result = service.run_channel_first_prepare(
            1, channel_url="https://example.com/channel"
        )
    finally:
        mock_cm.stop()

    assert result["success"] is True
    assert result["no_new_articles"] is True
    assert result["message"] == "No new articles were found"
    assert result["target_youtube_ids"] == []
    assert result["transcripts_reused"] == 0
    assert result["transcripts_fetched"] == 0


def test_channel_first_fetches_newest_upload_without_transcript(temp_database):
    db = temp_database
    _seed_transcript(db, "done", with_article=True)

    stub_mgr = MagicMock()
    stub_mgr.get_transcript.return_value = {
        "source": "YouTube Transcript API",
        "transcript": "fresh text",
    }

    service = PipelineService(db, stub_mgr, None, None)
    mock_cm, _ = _patch_queue(["fresh", "done"])
    try:
        with patch.object(service, "_is_unplayable_video_error", return_value=False):
            with patch("app.services.pipeline_service.time.sleep"):
                result = service.run_channel_first_prepare(
                    1, channel_url="https://example.com/channel"
                )
    finally:
        mock_cm.stop()

    assert result["success"] is True
    assert result["target_youtube_ids"] == ["fresh"]
    assert result["transcripts_fetched"] == 1
    stub_mgr.get_transcript.assert_called_once_with("fresh", allow_whisper_fallback=True)


def test_channel_first_no_new_when_all_transcribed(temp_database):
    db = temp_database
    _seed_transcript(db, "a", with_article=True)
    _seed_transcript(db, "b", with_article=False)

    service = PipelineService(db, MagicMock(), None, None)
    mock_cm, _ = _patch_queue(["a", "b"])
    try:
        result = service.run_channel_first_prepare(
            3, channel_url="https://example.com/channel"
        )
    finally:
        mock_cm.stop()

    assert result["success"] is True
    assert result["no_new_articles"] is True
    assert result["message"] == "No new articles were found"


def test_channel_first_aborts_on_proxy_407(temp_database):
    """A single HTTP 407 from Whisper/yt-dlp must stop the channel walk."""
    db = temp_database

    stub_mgr = MagicMock()
    stub_mgr.get_transcript.side_effect = Exception(
        "Unable to connect to proxy: Tunnel connection failed: 407 "
        "Proxy Authentication Required"
    )

    service = PipelineService(db, stub_mgr, None, None)
    mock_cm, _ = _patch_queue(["fail1", "fail2", "fail3"])
    try:
        with patch("app.services.pipeline_service.time.sleep"):
            result = service.run_channel_first_prepare(
                1, channel_url="https://example.com/channel"
            )
    finally:
        mock_cm.stop()

    assert result["success"] is False
    assert result["error_code"] == "PROXY_AUTH_FAILED"
    assert result["transcripts_failed"] == 1
    assert "407" in result["message"]
    stub_mgr.get_transcript.assert_called_once_with(
        "fail1", allow_whisper_fallback=True
    )


def test_is_proxy_auth_error_detects_407():
    assert PipelineService._is_proxy_auth_error(
        Exception("Tunnel connection failed: 407 Proxy Authentication Required")
    )
    assert not PipelineService._is_proxy_auth_error(
        Exception("Subtitles are disabled for this video")
    )
