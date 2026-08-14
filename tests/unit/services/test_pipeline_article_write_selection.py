"""Unit tests for pipeline article-write youtube_id handoff."""

from unittest.mock import MagicMock, patch

import pytest

from app.data.create_database import Database
from app.data.enum_classes import ArticleType, Journalist, Tone
from app.services.pipeline_service import PipelineService


@pytest.fixture
def temp_database():
    db = Database(":memory:")
    yield db
    if db.is_connected:
        db.close()


def _seed_journalist(db: Database) -> int:
    db.cursor.execute(
        "INSERT INTO journalists (full_name, first_name, last_name) VALUES (?, ?, ?)",
        ("Test Journalist", "Test", "Journalist"),
    )
    db.conn.commit()
    return db.cursor.lastrowid


def _seed_transcript(db: Database, youtube_id: str) -> int:
    db.cursor.execute(
        "INSERT INTO transcripts (committee, youtube_id, content) VALUES (?, ?, ?)",
        ("test-committee", youtube_id, "transcript body"),
    )
    db.conn.commit()
    return db.cursor.lastrowid


def _seed_anchor(db: Database, youtube_id: str) -> None:
    db.cursor.execute(
        """
        INSERT INTO anchors (
            youtube_id, run_id, doc_type, anchor_text, text_to_embed,
            extractor_name, created_at
        ) VALUES (?, 'run-1', 'factual_anchor', ?, ?, 'Gemma Nye', '2026-01-01')
        """,
        (youtube_id, "anchor text", "anchor text"),
    )
    db.conn.commit()


def test_only_youtube_ids_writes_extracted_video_not_oldest_backlog(temp_database):
    db = temp_database
    _seed_transcript(db, "old-backlog")
    _seed_anchor(db, "old-backlog")
    _seed_transcript(db, "fresh-video")
    _seed_anchor(db, "fresh-video")

    service = PipelineService(db, None, MagicMock(), None)
    journalist_id = _seed_journalist(db)

    mock_journalist = MagicMock()
    mock_journalist.generate_article.return_value = {
        "title": "Fresh Title",
        "content": "<p>fresh body</p>",
    }

    with patch.object(
        service, "_resolve_journalist_instance", return_value=(mock_journalist, journalist_id)
    ):
        with patch.object(service, "build_article_context_from_anchors", return_value="anchors"):
            with patch.object(service, "_build_journalist_full_context", return_value="full"):
                with patch.object(service, "get_latest_executive_summary_bullets", return_value=[]):
                    with patch.object(service, "get_unresolved_audit_notes", return_value=[]):
                        result = service.run_bulk_write_articles(
                            1,
                            Journalist.FR_J1,
                            Tone.PROFESSIONAL,
                            ArticleType.SEQUENTIAL_NEWS,
                            only_youtube_ids=["fresh-video"],
                        )

    assert result["articles_generated"] == 1
    assert result["results"][0]["youtube_id"] == "fresh-video"
    assert db.get_article_by_youtube_id("fresh-video") is not None
    assert db.get_article_by_youtube_id("old-backlog") is None
