"""Pipeline run endpoint."""

import logging
import os
import time
import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.dependencies import AppDependencies
from app.data.enum_classes import (
    ArticleType,
    Artist,
    Extractor,
    ImageModel,
    Journalist,
    PipelineQueueMode,
    TextModel,
    Tone,
    resolve_gemini_text_model,
)
from app.services.pipeline_profiler import PipelineProfiler
from app.agent_kit.utility_classes import run_logging

router = APIRouter(tags=["pipeline"])
logger = logging.getLogger(__name__)


@router.post("/pipeline/run")
async def run_data_pipeline(
    amount: int,
    channel_url: Optional[str] = None,
    queue_mode: PipelineQueueMode = PipelineQueueMode.USE_WHISPER,
    auto_build: bool = Query(
        default=True,
        description=(
            "Top-up behavior for transcript fetch when queue is short. "
            "When true and the queue holds fewer caption-eligible videos than "
            "`amount`, the pipeline auto-builds missing queue items up to `amount` "
            "before fetching transcripts. When false, only already-queued items "
            "are fetched. Under Skip Whisper, the initial queue build is still "
            "skipped, but auto_build may top up caption-eligible items during fetch."
        ),
    ),
    journalist: Journalist = Journalist.FR_J1,
    tone: Tone = Tone.PROFESSIONAL,
    article_type: ArticleType = ArticleType.SEQUENTIAL_NEWS,
    extractor: Extractor = Extractor.GEMMA_NYE,
    artist: Artist = Artist.FRA1,
    extractor_text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_PRO,
        description=(
            "Text model used by the extractor stage when converting transcripts "
            "into anchor envelopes. Must resolve to a Gemini model for this stage."
        ),
    ),
    journalist_text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_PRO,
        description=(
            "Text model used by the journalist stage to write article body content "
            "from extracted anchors."
        ),
    ),
    image_model: Optional[ImageModel] = Query(
        default=ImageModel.GPT_IMAGE_1,
        description=(
            "Image generation model used for article cover images in the "
            "image-generation stage."
        ),
    ),
    snippet_text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_FLASH,
        description=(
            "Text model used to condense the article context into an image prompt "
            "snippet before calling the image model."
        ),
    ),
    sync_to_wordpress: bool = True,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Run the full data pipeline end-to-end.

    Stages (in order): build queue (or skip) → fetch transcripts → extract
    anchors → write articles → bullet points → cover images → optional
    WordPress sync.

    Parameters
    ----------
    - **amount**: Target number of items to process per stage (e.g. number of
      transcripts to fetch, articles to write).
    - **channel_url**: YouTube channel to source new videos from. Falls back
      to the ``DEFAULT_YOUTUBE_CHANNEL_URL`` env var when omitted.
    - **queue_mode**:
      - ``Use Whisper`` *(default)* — build the queue from the channel, then fetch
        transcripts; use Whisper for videos that lack native captions.
      - ``Skip Whisper`` — do **not** build the queue from the
        channel, and only process videos that already have captions
        (Whisper-needed items are excluded for this run).
    - **auto_build**: Top-up safety net for the transcript-fetch stage. When
      ``True`` and the queue holds fewer caption-eligible videos than
      ``amount``, the pipeline scrapes ``channel_url`` to add the shortfall
      before fetching (newly queued items still respect caption availability).
      When ``False``, only videos already in the queue are processed. Under
      ``Skip Whisper``, the initial queue build is still skipped, but
      ``auto_build`` may still top up caption-eligible items during fetch.
    - **extractor / extractor_text_model**: Extractor persona and optional
      unified text model override used for anchor extraction. The extractor
      stage only accepts Gemini-backed model values.
    - **journalist / tone / article_type**: Persona, voice, and format
      passed to the AI journalist used for the article-writing stage.
    - **journalist_text_model**: Optional override for which text-LLM
      provider + model the journalist uses to write article bodies.
    - **image_model**: Image-generation model used for the cover-art stage.
    - **snippet_text_model**: Optional text model for artist snippet
      condensation before image prompting.
    - **sync_to_wordpress**: When ``True``, push newly imaged articles to
      WordPress after generation; when ``False``, skip the sync step.
    """
    logger.info(
        "Pipeline run started: amount=%s queue_mode=%s sync_to_wordpress=%s",
        amount,
        queue_mode.value,
        sync_to_wordpress,
    )
    if not deps.database:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database not available",
        )
    if amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="amount must be a positive integer",
        )
    channel_url = channel_url or os.environ.get("DEFAULT_YOUTUBE_CHANNEL_URL", "")
    pipeline = deps.pipeline_service
    if not pipeline:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Pipeline service not available",
        )
    try:
        resolve_gemini_text_model(
            extractor_text_model,
            field_name="extractor_text_model",
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    resolved_journalist_text_model = journalist_text_model
    resolved_image_model = image_model or ImageModel.GPT_IMAGE_1

    profiler = PipelineProfiler(
        pipeline_run_id=str(uuid.uuid4()),
        params={
            "amount": amount,
            "queue_mode": queue_mode.value,
            "sync_to_wordpress": sync_to_wordpress,
        },
    )
    profiler.mark_received()

    aggregated = {
        "success": True,
        "message": "Pipeline run complete",
        "amount": amount,
        "queue_mode": queue_mode.value,
        "model_selection": {
            "extractor": extractor.value,
            "artist": artist.value,
            "extractor_text_model": (
                extractor_text_model.value if extractor_text_model else None
            ),
            "journalist_text_model": (
                resolved_journalist_text_model.value
                if resolved_journalist_text_model
                else None
            ),
            "snippet_text_model": (
                snippet_text_model.value if snippet_text_model else None
            ),
            "image_model": resolved_image_model.value,
        },
        "queue_build": None,
        "transcript_fetch": None,
        "anchor_extract": None,
        "article_write": None,
        "bullet_points": None,
        "image_generate": None,
        "wordpress_sync": None,
        "profiler": None,
    }

    def log_step_outcome(step_name: str, result: Optional[Dict[str, Any]]) -> str:
        """Emit a compact, consistent log line for each pipeline step outcome.

        Returns the derived status string so callers can record the same value
        on the profiler stage.
        """
        if result is None:
            logger.info(
                "Pipeline step outcome: step=%s status=unknown message=no-result",
                step_name,
            )
            return "unknown"

        status_value = result.get("success")
        if status_value is None and result.get("skipped") is True:
            status = "skipped"
        elif status_value is True:
            status = "success"
        elif status_value is False:
            status = "no-work-or-failed"
        else:
            status = "unknown"

        details = []
        for key in (
            "transcripts_fetched",
            "transcripts_failed",
            "articles_generated",
            "articles_failed",
            "anchors_extracted",
            "anchors_failed",
            "processed",
            "skipped",
            "skipped_existing",
            "images_generated",
            "images_failed",
            "synced",
            "failed",
        ):
            if key in result:
                details.append(f"{key}={result.get(key)}")

        message = result.get("message") or result.get("error") or "n/a"
        detail_text = " ".join(details) if details else "none"
        logger.info(
            "Pipeline step outcome: step=%s status=%s message=%s details=%s",
            step_name,
            status,
            message,
            detail_text,
        )
        return status

    # WordPress IDs are used only at sync time (update/upsert), not to skip channel work.
    try:
        skip_queue_build = queue_mode == PipelineQueueMode.SKIP_WHISPER
        if skip_queue_build:
            profiler.begin_stage("queue_build")
            aggregated["queue_build"] = {
                "skipped": True,
                "message": "Queue build skipped (Skip Whisper mode)",
            }
            profiler.end_stage(
                "queue_build",
                log_step_outcome("queue_build", aggregated["queue_build"]),
            )
        else:
            profiler.mark_ready()
            profiler.begin_stage("queue_build")
            try:
                aggregated["queue_build"] = await pipeline.run_build_queue(
                    channel_url, amount, skip_youtube_ids_on_wp=set()
                )
                profiler.end_stage(
                    "queue_build",
                    log_step_outcome("queue_build", aggregated["queue_build"]),
                )
            except Exception as e:
                aggregated["success"] = False
                aggregated["queue_build"] = {"error": str(e)}
                logger.error(f"Pipeline queue build failed: {e}")
                profiler.end_stage(
                    "queue_build",
                    log_step_outcome("queue_build", aggregated["queue_build"]),
                )
                return aggregated

        include_whisper_items = queue_mode == PipelineQueueMode.USE_WHISPER
        profiler.mark_ready()
        profiler.begin_stage("transcript_fetch")
        pipeline_targets: list[str] = []
        try:
            prepare_result = await pipeline.run_channel_first_prepare(
                amount,
                channel_url,
                include_whisper_items=include_whisper_items,
            )
            pipeline_targets = list(prepare_result.get("target_youtube_ids") or [])
            aggregated["transcript_fetch"] = prepare_result
            profiler.end_stage(
                "transcript_fetch",
                log_step_outcome("transcript_fetch", aggregated["transcript_fetch"]),
            )
        except Exception as e:
            aggregated["success"] = False
            aggregated["transcript_fetch"] = {"error": str(e)}
            logger.error(f"Pipeline channel-first prepare failed: {e}")
            profiler.end_stage(
                "transcript_fetch",
                log_step_outcome("transcript_fetch", aggregated["transcript_fetch"]),
            )
            return aggregated

        if not aggregated["transcript_fetch"].get("success"):
            aggregated["success"] = False
            logger.error(
                "Pipeline stopping: no targets selected this run: %s",
                aggregated["transcript_fetch"].get("message", "no targets"),
            )
            return aggregated

        target_count = len(pipeline_targets)
        profiler.begin_stage("anchor_extract")
        try:
            aggregated["anchor_extract"] = await pipeline.run_bulk_extract_anchors(
                target_count,
                extractor=extractor,
                text_model=extractor_text_model,
                skip_youtube_ids=None,
                only_youtube_ids=pipeline_targets,
            )
            profiler.end_stage(
                "anchor_extract",
                log_step_outcome("anchor_extract", aggregated["anchor_extract"]),
            )
        except Exception as e:
            aggregated["success"] = False
            aggregated["anchor_extract"] = {"error": str(e)}
            logger.error(f"Pipeline anchor extraction failed: {e}")
            profiler.end_stage(
                "anchor_extract",
                log_step_outcome("anchor_extract", aggregated["anchor_extract"]),
            )
            return aggregated

        profiler.begin_stage("article_write")
        try:
            aggregated["article_write"] = await pipeline.run_bulk_write_articles(
                target_count,
                journalist,
                tone,
                article_type,
                skip_youtube_ids=None,
                only_youtube_ids=pipeline_targets,
                text_model=resolved_journalist_text_model,
            )
            profiler.end_stage(
                "article_write",
                log_step_outcome("article_write", aggregated["article_write"]),
            )
        except Exception as e:
            aggregated["success"] = False
            aggregated["article_write"] = {"error": str(e)}
            logger.error(f"Pipeline article write failed: {e}")
            profiler.end_stage(
                "article_write",
                log_step_outcome("article_write", aggregated["article_write"]),
            )
            return aggregated

        profiler.begin_stage("bullet_points")
        try:
            aggregated["bullet_points"] = pipeline.run_bullet_points_batch(amount)
            profiler.end_stage(
                "bullet_points",
                log_step_outcome("bullet_points", aggregated["bullet_points"]),
            )
        except Exception as e:
            aggregated["success"] = False
            aggregated["bullet_points"] = {"error": str(e)}
            logger.error(f"Pipeline bullet points failed: {e}")
            profiler.end_stage(
                "bullet_points",
                log_step_outcome("bullet_points", aggregated["bullet_points"]),
            )
            return aggregated

        profiler.begin_stage("image_generate")
        try:
            aggregated["image_generate"] = pipeline.run_image_batch(
                target_count,
                artist,
                resolved_image_model,
                snippet_text_model=snippet_text_model,
                only_youtube_ids=pipeline_targets,
            )
            profiler.end_stage(
                "image_generate",
                log_step_outcome("image_generate", aggregated["image_generate"]),
            )
        except Exception as e:
            aggregated["success"] = False
            aggregated["image_generate"] = {"error": str(e)}
            logger.error(f"Pipeline image generate failed: {e}")
            profiler.end_stage(
                "image_generate",
                log_step_outcome("image_generate", aggregated["image_generate"]),
            )
            return aggregated

        profiler.begin_stage("wordpress_sync")
        if sync_to_wordpress and deps.database:
            wp_svc = deps.wordpress_sync_service
            if wp_svc:
                synced = 0
                updated = 0
                created = 0
                failed = 0
                errors = []
                try:
                    if not pipeline_targets:
                        logger.info(
                            "Pipeline WordPress sync skipped: no pipeline targets"
                        )
                    for youtube_id in pipeline_targets:
                        yid = (youtube_id or "").strip()
                        if not yid:
                            continue
                        try:
                            _wp_perf = time.perf_counter()
                            result = wp_svc.sync_regenerated_article_to_wordpress(yid)
                            run_logging.record_stage(
                                yid,
                                "wordpress_sync",
                                "WordPress publish",
                                time.perf_counter() - _wp_perf,
                            )
                            if result.get("success"):
                                synced += 1
                                if result.get("created"):
                                    created += 1
                                else:
                                    updated += 1
                            else:
                                failed += 1
                                err_msg = result.get("error", "Unknown error")
                                errors.append({"youtube_id": yid, "error": err_msg})
                                logger.warning(
                                    "Pipeline WordPress sync failed for youtube_id=%s: %s",
                                    yid,
                                    err_msg,
                                )
                        except Exception as e:
                            failed += 1
                            errors.append({"youtube_id": yid, "error": str(e)})
                            logger.error(
                                "Pipeline WordPress sync raised for youtube_id=%s: %s",
                                yid,
                                e,
                                exc_info=True,
                            )
                    aggregated["wordpress_sync"] = {
                        "synced": synced,
                        "updated": updated,
                        "created": created,
                        "failed": failed,
                        "errors": errors,
                    }
                    profiler.end_stage(
                        "wordpress_sync",
                        log_step_outcome("wordpress_sync", aggregated["wordpress_sync"]),
                    )
                except Exception as e:
                    aggregated["success"] = False
                    aggregated["wordpress_sync"] = {
                        "error": str(e),
                        "synced": synced,
                        "updated": updated,
                        "created": created,
                        "failed": failed,
                        "errors": errors,
                    }
                    logger.error("Pipeline WordPress sync failed: %s", e, exc_info=True)
                    profiler.end_stage(
                        "wordpress_sync",
                        log_step_outcome("wordpress_sync", aggregated["wordpress_sync"]),
                    )
            else:
                aggregated["wordpress_sync"] = {
                    "skipped": True,
                    "message": "WordPress sync skipped (sync service unavailable)",
                }
                profiler.end_stage(
                    "wordpress_sync",
                    log_step_outcome("wordpress_sync", aggregated["wordpress_sync"]),
                )
        else:
            aggregated["wordpress_sync"] = {
                "skipped": True,
                "message": "WordPress sync skipped",
            }
            profiler.end_stage(
                "wordpress_sync",
                log_step_outcome("wordpress_sync", aggregated["wordpress_sync"]),
            )

        transcript_result = aggregated.get("transcript_fetch") or {}
        extract_result = aggregated.get("anchor_extract") or {}
        article_result = aggregated.get("article_write") or {}
        image_result = aggregated.get("image_generate") or {}
        wp_result = aggregated.get("wordpress_sync") or {}
        logger.info(
            "Pipeline run completed: success=%s transcripts_fetched=%s anchors_extracted=%s articles_generated=%s images_generated=%s wp_synced=%s wp_failed=%s",
            aggregated.get("success", True),
            transcript_result.get("transcripts_fetched", 0),
            extract_result.get("anchors_extracted", 0),
            article_result.get("articles_generated", 0),
            image_result.get("images_generated", 0),
            wp_result.get("synced", 0),
            wp_result.get("failed", 0),
        )
        return aggregated
    finally:
        aggregated["profiler"] = profiler.finish(aggregated.get("success", True))


@router.post("/pipeline/regenerate/{amount}")
async def regenerate_articles_from_anchors(
    amount: int,
    journalist: Journalist = Journalist.FR_J1,
    tone: Tone = Tone.PROFESSIONAL,
    article_type: ArticleType = ArticleType.SEQUENTIAL_NEWS,
    extractor: Extractor = Extractor.GEMMA_NYE,
    extractor_text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_PRO,
        description=(
            "Text model used by the extractor stage when converting transcripts "
            "into anchor envelopes. Must resolve to a Gemini model for this stage."
        ),
    ),
    journalist_text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_PRO,
        description=(
            "Text model used by the journalist stage to regenerate article body content "
            "from extracted anchors."
        ),
    ),
    artist: Artist = Artist.FRA1,
    image_model: Optional[ImageModel] = Query(
        default=ImageModel.GPT_IMAGE_1,
        description=(
            "Image generation model used when cover art is missing before WordPress create-on-miss sync."
        ),
    ),
    snippet_text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_FLASH,
        description=(
            "Text model used to condense article context into an image prompt snippet "
            "before calling the image model."
        ),
    ),
    sync_to_wordpress: bool = True,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Batch extract anchors and write or refresh articles (body + bullets).

    For each transcript without anchors (up to ``amount``):

    1. Run anchor extraction via :meth:`~app.services.pipeline_service.PipelineService.run_bulk_extract_anchors`.
    2. For each successful extraction, generate article content from anchors. When a local
       SQLite article row already exists, content and bullets are updated in place (title
       unchanged). When only a transcript exists, a new ``articles`` row is inserted.
    3. Optionally sync to WordPress via ``update-article-body`` (updates existing posts
       or creates a draft with meeting_date, featured_image, and committee category when
       none match ``youtube_id``). Cover art is generated automatically when missing before
       a WordPress create-on-miss sync.

    When fewer eligible transcripts exist than ``amount``, the response ``message`` reports
    ``requested``, ``found_without_anchors``, and how many were processed.
    """
    if not deps.database:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database not available",
        )
    if amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="amount must be a positive integer",
        )
    pipeline = deps.pipeline_service
    if not pipeline:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Pipeline service not available",
        )
    if sync_to_wordpress and not deps.wordpress_sync_service:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="WordPress sync service not available",
        )
    try:
        resolve_gemini_text_model(
            extractor_text_model,
            field_name="extractor_text_model",
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    wp_svc = deps.wordpress_sync_service

    on_wp_ids: set[str] = set()
    if sync_to_wordpress and wp_svc:
        try:
            on_wp_ids = wp_svc.get_article_youtube_ids()
        except Exception as e:
            logger.warning(
                "Regenerate: get_article_youtube_ids failed (proceeding with empty set): %s",
                e,
            )

    resolved_image_model = image_model or ImageModel.GPT_IMAGE_1

    extract_batch = await pipeline.run_bulk_extract_anchors(
        amount,
        extractor=extractor,
        text_model=extractor_text_model,
    )

    requested = extract_batch.get("requested", amount)
    found_without_anchors = extract_batch.get("found_without_anchors", 0)
    anchors_extracted = extract_batch.get("anchors_extracted", 0)
    anchors_failed = extract_batch.get("anchors_failed", 0)

    articles_regenerated = 0
    articles_failed = 0
    wordpress_synced = 0
    wordpress_failed = 0
    results: list[Dict[str, Any]] = []

    for extract_result in extract_batch.get("results", []):
        youtube_id = (extract_result.get("youtube_id") or "").strip()
        item: Dict[str, Any] = {
            "youtube_id": youtube_id,
            "article_id": None,
            "extract": extract_result,
            "regenerate": None,
            "image": None,
            "wordpress": None,
        }

        if not extract_result.get("success"):
            results.append(item)
            continue

        regenerate_result = pipeline.regenerate_article_from_anchors(
            youtube_id,
            journalist=journalist,
            tone=tone,
            article_type=article_type,
            text_model=journalist_text_model,
        )
        item["regenerate"] = regenerate_result
        if regenerate_result.get("article_id") is not None:
            item["article_id"] = regenerate_result["article_id"]
        if regenerate_result.get("title") is not None:
            item["title"] = regenerate_result["title"]

        if regenerate_result.get("success"):
            articles_regenerated += 1
            if sync_to_wordpress and wp_svc:
                article_id = regenerate_result.get("article_id")
                create_on_miss = youtube_id not in on_wp_ids
                if create_on_miss and article_id is not None and deps.database:
                    deps.database.cursor.execute(
                        "SELECT id FROM art WHERE article_id = ?",
                        (article_id,),
                    )
                    if not deps.database.cursor.fetchone():
                        image_result = pipeline.generate_image_for_article(
                            article_id,
                            artist,
                            resolved_image_model,
                            snippet_text_model=snippet_text_model,
                        )
                        item["image"] = image_result
                        if not image_result.get("success"):
                            item["wordpress"] = {
                                "success": False,
                                "error": image_result.get("error", "Image generation failed"),
                            }
                            wordpress_failed += 1
                            results.append(item)
                            continue
                wp_result = wp_svc.sync_regenerated_article_to_wordpress(
                    youtube_id,
                    created=regenerate_result.get("mode") == "created",
                )
                item["wordpress"] = wp_result
                if wp_result.get("success"):
                    wordpress_synced += 1
                else:
                    wordpress_failed += 1
        else:
            articles_failed += 1

        results.append(item)

    if found_without_anchors < requested:
        message = (
            f"Requested {requested} transcripts without anchors; "
            f"found {found_without_anchors}; processed {len(extract_batch.get('results', []))}."
        )
    else:
        message = extract_batch.get("message", f"Processed {len(results)} item(s)")

    return {
        "success": True,
        "requested": requested,
        "found_without_anchors": found_without_anchors,
        "anchors_extracted": anchors_extracted,
        "anchors_failed": anchors_failed,
        "articles_regenerated": articles_regenerated,
        "articles_failed": articles_failed,
        "wordpress_synced": wordpress_synced,
        "wordpress_failed": wordpress_failed,
        "results": results,
        "message": message,
    }
