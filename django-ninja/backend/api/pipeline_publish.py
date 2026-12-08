"""Publish new pipeline articles to search, RAG, and (optionally) the static site."""

from __future__ import annotations

import logging
import os
import urllib.error
import urllib.request
from typing import Any, Iterable

from api.embeddings import EmbeddingError
from api.typesense_articles import TypesenseUnavailable

logger = logging.getLogger(__name__)


def _int_ids(values: Iterable[Any]) -> list[int]:
    ids: list[int] = []
    for value in values:
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    return ids


def _youtube_ids(values: Iterable[Any]) -> list[str]:
    return [str(value).strip() for value in values if str(value or "").strip()]


def index_new_articles(article_ids: Iterable[Any]) -> dict[str, Any]:
    ids = _int_ids(article_ids)
    if not ids:
        return {"skipped": True, "indexed": 0, "message": "No new articles to index"}
    try:
        from api.models import Article
        from api.typesense_articles import index_articles

        qs = (
            Article.objects.filter(pk__in=ids)
            .exclude(title="")
            .exclude(title__isnull=True)
            .select_related("category", "transcript")
        )
        indexed = index_articles(qs)
        return {"success": True, "indexed": indexed}
    except TypesenseUnavailable as exc:
        logger.warning("Pipeline Typesense index skipped: %s", exc)
        return {"success": False, "indexed": 0, "error": str(exc)}
    except Exception as exc:
        logger.exception("Pipeline Typesense index failed")
        return {"success": False, "indexed": 0, "error": str(exc)}


def reindex_all_articles() -> dict[str, Any]:
    """Upsert every titled article into Typesense."""
    try:
        from api.typesense_articles import index_articles

        indexed = index_articles()
        return {"success": True, "indexed": indexed}
    except TypesenseUnavailable as exc:
        logger.warning("Pipeline Typesense reindex skipped: %s", exc)
        return {"success": False, "indexed": 0, "error": str(exc)}
    except Exception as exc:
        logger.exception("Pipeline Typesense reindex failed")
        return {"success": False, "indexed": 0, "error": str(exc)}


def embed_pipeline_rows(
    *,
    youtube_ids: Iterable[Any] = (),
    article_ids: Iterable[Any] = (),
) -> dict[str, Any]:
    ids = _int_ids(article_ids)
    yids = _youtube_ids(youtube_ids)
    if not ids and not yids:
        return {
            "skipped": True,
            "embedded": 0,
            "message": "No new rows to embed",
        }
    try:
        from api.models import Anchor, Article, TranscriptChunk
        from api.vector_write import embed_queryset

        articles_embedded = 0
        anchors_embedded = 0
        chunks_embedded = 0
        if ids:
            articles_embedded = embed_queryset(Article.objects.filter(pk__in=ids))
        if yids:
            anchors_embedded = embed_queryset(
                Anchor.objects.filter(transcript_id__in=yids)
            )
            chunks_embedded = embed_queryset(
                TranscriptChunk.objects.filter(transcript__youtube_id__in=yids)
            )
        embedded = articles_embedded + anchors_embedded + chunks_embedded
        return {
            "success": True,
            "embedded": embedded,
            "articles_embedded": articles_embedded,
            "anchors_embedded": anchors_embedded,
            "chunks_embedded": chunks_embedded,
        }
    except EmbeddingError as exc:
        logger.warning("Pipeline embeddings skipped: %s", exc)
        return {"success": False, "embedded": 0, "error": str(exc)}
    except Exception as exc:
        logger.exception("Pipeline embeddings failed")
        return {"success": False, "embedded": 0, "error": str(exc)}


def request_site_rebuild() -> dict[str, Any]:
    url = os.environ.get("SITE_REBUILD_URL", "").strip()
    if not url:
        return {
            "skipped": True,
            "message": "SITE_REBUILD_URL is not set",
        }
    timeout = float(os.environ.get("SITE_REBUILD_TIMEOUT", "600"))
    try:
        request = urllib.request.Request(url, data=b"", method="POST")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            ok = 200 <= int(status) < 300
            return {"success": ok, "status": int(status)}
    except urllib.error.HTTPError as exc:
        logger.warning("Static site rebuild webhook returned %s", exc.code)
        return {"success": False, "status": exc.code, "error": str(exc)}
    except Exception as exc:
        logger.warning("Static site rebuild webhook failed: %s", exc)
        return {"success": False, "error": str(exc)}


def run_storyline_desk_safe(*, youtube_ids: Iterable[Any] = ()) -> dict[str, Any]:
    """Run the storyline desk after embeddings; never raise into publish."""
    yids = _youtube_ids(youtube_ids)
    if not yids:
        return {"skipped": True, "message": "No youtube ids for storyline desk"}
    try:
        from api.models import StorylineDeskRun
        from api.storyline_desk import desk_run_to_dict, run_storyline_desk

        result = run_storyline_desk(
            youtube_ids=yids,
            trigger=StorylineDeskRun.Trigger.PIPELINE,
        )
        if isinstance(result, dict):
            return result
        return {"success": True, "run": desk_run_to_dict(result)}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Pipeline storyline desk failed")
        return {"success": False, "error": str(exc)}


def publish_pipeline_content(
    *,
    article_ids: Iterable[Any] = (),
    youtube_ids: Iterable[Any] = (),
    rebuild: bool = False,
) -> dict[str, Any]:
    ids = _int_ids(article_ids)
    embed = embed_pipeline_rows(youtube_ids=youtube_ids, article_ids=ids)
    desk = run_storyline_desk_safe(youtube_ids=youtube_ids)
    search = reindex_all_articles()
    site = request_site_rebuild() if rebuild else {
        "skipped": True,
        "message": "Static rebuild skipped",
    }
    return {
        "embed_vectors": embed,
        "storyline_desk": desk,
        "search_index": search,
        "site_rebuild": site,
    }
