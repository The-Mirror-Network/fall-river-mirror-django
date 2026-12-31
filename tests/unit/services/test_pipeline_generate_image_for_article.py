"""Unit tests for single-article image generation in PipelineService."""

from unittest.mock import MagicMock, patch

import pytest

from app.data.enum_classes import Artist, ImageModel
from app.services.pipeline_service import PipelineService


def _pipeline_service(db, image_svc):
    return PipelineService(
        database=db,
        transcript_manager=MagicMock(),
        journalist_manager=MagicMock(),
        image_service=image_svc,
    )


def test_generate_image_for_article_skips_when_art_exists():
    db = MagicMock()
    db.get_article_by_id.return_value = {
        "id": 5,
        "title": "Title",
        "bullet_points": "<ul><li>a</li></ul>",
        "transcript_id": 1,
        "youtube_id": "yt-5",
    }
    db.cursor.fetchone.return_value = (99,)

    svc = _pipeline_service(db, MagicMock())
    with patch("app.services.pipeline_service.FRA1") as fra1:
        result = svc.generate_image_for_article(5, Artist.FRA1, ImageModel.GPT_IMAGE_2_6_FLARE)

    assert result["success"] is True
    assert result["skipped"] is True
    assert result["reason"] == "Art exists"
    fra1.assert_not_called()


def test_generate_image_for_article_success():
    db = MagicMock()
    db.get_article_by_id.return_value = {
        "id": 5,
        "title": "Title",
        "bullet_points": "<ul><li>a</li></ul>",
        "transcript_id": 1,
        "youtube_id": "yt-5",
    }
    db.cursor.fetchone.return_value = None
    db.add_art.return_value = 77

    image_svc = MagicMock()
    png = b"\x89PNG\r\n\x1a\nbytes"
    image_svc.decode_url.return_value = png

    svc = _pipeline_service(db, image_svc)
    mock_artist = MagicMock()
    mock_artist.generate_image.return_value = {
        "image_url": "https://example.com/img.png",
        "prompt_used": "prompt",
        "artist": "FRA1",
    }

    with patch("app.services.pipeline_service.FRA1", return_value=mock_artist):
        result = svc.generate_image_for_article(5, Artist.FRA1, ImageModel.GPT_IMAGE_2_6_FLARE)

    assert result["success"] is True
    assert result["art_id"] == 77
    image_svc.decode_url.assert_called_once_with("https://example.com/img.png")
    db.add_art.assert_called_once_with(
        prompt="prompt",
        image_url=None,
        image_data=png,
        medium=None,
        aesthetic=None,
        title="Title",
        artist_name="FRA1",
        snippet=None,
        transcript_id=1,
        article_id=5,
        model="gpt-image-2.6-flare",
    )


def test_generate_image_for_article_fails_without_bullets():
    db = MagicMock()
    db.get_article_by_id.return_value = {
        "id": 5,
        "title": "Title",
        "bullet_points": "",
        "transcript_id": 1,
    }
    db.cursor.fetchone.return_value = None

    svc = _pipeline_service(db, MagicMock())
    with patch("app.services.pipeline_service.FRA1") as fra1:
        result = svc.generate_image_for_article(5, Artist.FRA1, ImageModel.GPT_IMAGE_2_6_FLARE)

    assert result["success"] is False
    assert "bullet_points" in result["error"]
    fra1.assert_not_called()
