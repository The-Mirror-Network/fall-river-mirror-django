"""Article endpoints: CRUD, generate, write, bullet points, strip tags."""

import re
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from app.dependencies import AppDependencies
from app.data.enum_classes import (
    ArticleType,
    CreateArticleRequest,
    Extractor,
    PartialUpdateRequest,
    Tone,
    Journalist,
    TextModel,
    resolve_gemini_text_model,
    resolve_text_model,
)
from app.agent_kit.agents.journalists.aurelius_stone import AureliusStone
from app.agent_kit.agents.journalists.base_journalist import ArticleGenerationError
from app.agent_kit.agents.journalists.fr_j1 import FRJ1
from app.agent_kit.utility_classes.video_jump_links import repair_video_jump_links

router = APIRouter(tags=["articles"])
logger = logging.getLogger(__name__)


def _build_anchor_context_for_youtube_id(
    deps: AppDependencies,
    youtube_id: str,
    *,
    extraction_result: Optional[Dict[str, Any]] = None,
) -> tuple:
    """Fetch transcript metadata and anchor-based generation context.

    When ``extraction_result`` is supplied (non-persisted preview extract), uses
    ``article_context`` / ``summary_bullets`` from that payload instead of the DB.
    """
    db = deps.database
    if not db:
        raise HTTPException(status_code=500, detail="Database not available")
    youtube_id = (youtube_id or "").strip()
    if not youtube_id:
        raise HTTPException(status_code=400, detail="youtube_id is required")
    transcript_data = db.get_transcript_by_youtube_id(youtube_id)
    if not transcript_data:
        raise HTTPException(
            status_code=404,
            detail=f"No transcript found with youtube_id {youtube_id}",
        )
    pipeline = deps.pipeline_service
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline service not available")

    if extraction_result is not None:
        anchor_context = extraction_result.get("article_context")
        if not anchor_context:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Anchor extraction produced no usable anchor context",
            )
        summary_bullets = extraction_result.get("summary_bullets") or []
        return transcript_data, anchor_context, summary_bullets

    anchor_context = pipeline.build_article_context_from_anchors(youtube_id)
    if not anchor_context:
        raise HTTPException(
            status_code=400,
            detail=(
                f"No anchors found for youtube_id {youtube_id}. "
                "Run extraction first before article generation."
            ),
        )
    summary_bullets = pipeline.get_latest_executive_summary_bullets(youtube_id)
    return transcript_data, anchor_context, summary_bullets


@router.get("/articles/count")
async def get_article_count(
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Get the total count of articles."""
    try:
        articles_db = deps.articles_db
        count = len(articles_db)
        logger.info(f"Article count: {count}")
        return {"total_articles": count, "message": f"There are {count} articles in the database"}
    except Exception as e:
        logger.error(f"Failed to get article count: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get article count: {str(e)}",
        )


@router.post("/articles/strip-h1-tags")
async def strip_h1_tags_from_articles(
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Strip all H1 tags (and their content) from all articles."""
    try:
        db = deps.database
        if not db:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database not initialized",
            )
        all_articles = db.get_all_articles()
        h1_pattern = re.compile(r"<h1[^>]*>.*?</h1>", re.DOTALL | re.IGNORECASE)
        modified_count = 0
        modified_ids = []
        articles_db = deps.articles_db
        for article in all_articles:
            content = article.get("content", "")
            if content and h1_pattern.search(content):
                new_content = h1_pattern.sub("", content)
                new_content = re.sub(r"\n\s*\n\s*\n", "\n\n", new_content)
                if db.update_article_content(article["id"], new_content):
                    modified_count += 1
                    modified_ids.append(article["id"])
                    if article["id"] in articles_db:
                        articles_db[article["id"]]["content"] = new_content
        logger.info(f"Stripped H1 tags from {modified_count} articles")
        return {
            "message": "Successfully processed articles",
            "articles_modified": modified_count,
            "modified_article_ids": modified_ids,
            "total_articles_scanned": len(all_articles),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to strip H1 tags: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to strip H1 tags: {str(e)}",
        )


@router.post("/articles/strip-fall-river-from-titles")
async def strip_fall_river_from_titles(
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Remove 'Fall River' from all article titles."""
    try:
        db = deps.database
        if not db:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database not initialized",
            )
        all_articles = db.get_all_articles()
        fall_river_pattern = re.compile(r"\bFall River'?s?\b[:\s]*", re.IGNORECASE)
        modified_count = 0
        modified_articles = []
        articles_db = deps.articles_db
        for article in all_articles:
            title = article.get("title", "")
            if title and fall_river_pattern.search(title):
                new_title = fall_river_pattern.sub("", title)
                new_title = re.sub(r"\s+", " ", new_title).strip()
                if new_title and new_title[0].islower():
                    new_title = new_title[0].upper() + new_title[1:]
                if new_title and db.update_article_title(article["id"], new_title):
                    modified_count += 1
                    modified_articles.append({"id": article["id"], "old_title": title, "new_title": new_title})
                    if article["id"] in articles_db:
                        articles_db[article["id"]]["title"] = new_title
        logger.info(f"Removed 'Fall River' from {modified_count} article titles")
        return {
            "message": "Successfully processed articles",
            "articles_modified": modified_count,
            "modified_articles": modified_articles,
            "total_articles_scanned": len(all_articles),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to strip Fall River from titles: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to strip Fall River from titles: {str(e)}",
        )


@router.get("/articles/", response_model=List[Dict[str, Any]])
async def get_all_articles(
    skip: int = 0,
    limit: int = 100,
    article_type: Optional[ArticleType] = None,
    tone: Optional[Tone] = None,
    committee: Optional[str] = None,
    deps: AppDependencies = Depends(AppDependencies),
) -> List[Dict[str, Any]]:
    """Retrieve all articles with optional filtering."""
    try:
        articles_db = deps.articles_db
        articles = list(articles_db.values())
        if article_type:
            articles = [a for a in articles if a.get("article_type") == article_type.value]
        if tone:
            articles = [a for a in articles if a.get("tone") == tone.value]
        if committee:
            articles = [a for a in articles if a.get("committee") == committee]
        articles = articles[skip : skip + limit]
        logger.info(f"Retrieved {len(articles)} articles")
        return articles
    except Exception as e:
        logger.error(f"Failed to retrieve articles: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve articles: {str(e)}",
        )


@router.get("/articles/{article_id}", response_model=Dict[str, Any])
async def get_article(
    article_id: str,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Retrieve a specific article by ID."""
    try:
        articles_db = deps.articles_db
        if article_id not in articles_db:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Article with ID {article_id} not found",
            )
        logger.info(f"Retrieved article with ID: {article_id}")
        return articles_db[article_id]
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to retrieve article {article_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve article: {str(e)}",
        )


@router.delete("/article/{article_id}")
def delete_article_endpoint(
    article_id: int,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Delete an article and its corresponding image."""
    try:
        db = deps.database
        if not db:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database not available",
            )
        article = db.get_article_by_id(article_id)
        if not article:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Article with ID {article_id} not found",
            )
        art_deleted_count = db.delete_art_by_article_id(article_id)
        success = db.delete_article_by_id(article_id)
        if success:
            logger.info(f"Successfully deleted article {article_id} and {art_deleted_count} linked image(s)")
            return {
                "success": True,
                "message": f"Article {article_id} and linked images deleted successfully",
                "article_id": article_id,
                "images_deleted": art_deleted_count,
            }
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete article {article_id}",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete article {article_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete article: {str(e)}",
        )


@router.delete("/articles/remove-duplicate-per-transcript")
def remove_duplicate_articles_per_transcript(
    dry_run: bool = False,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Find transcripts with more than one article and delete the extra article(s). Use dry_run=true to see what would be deleted without deleting. This endpoint never deletes transcripts."""
    try:
        db = deps.database
        if not db:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database not available",
            )
        cursor = db.cursor
        cursor.execute(
            """
            SELECT a.id, a.transcript_id
            FROM articles a
            JOIN (
                SELECT transcript_id, MIN(id) AS keep_id
                FROM articles
                WHERE transcript_id IS NOT NULL
                GROUP BY transcript_id
                HAVING COUNT(*) > 1
            ) sub ON a.transcript_id = sub.transcript_id AND a.id != sub.keep_id
            ORDER BY a.id
            """
        )
        rows = cursor.fetchall()
        to_delete = [r[0] for r in rows]
        transcripts_affected = len(set(r[1] for r in rows))
        if not to_delete:
            return {
                "success": True,
                "message": "No duplicate articles found (each transcript has at most one article).",
                "transcripts_affected": 0,
                "articles_deleted": 0,
                "art_deleted": 0,
                "deleted_article_ids": [],
                "dry_run": dry_run,
            }
        if len(to_delete) > 50:
            logger.warning(
                "remove-duplicate-per-transcript would delete %s articles (transcripts_affected=%s). Use dry_run=true to preview. This endpoint does NOT delete transcripts.",
                len(to_delete),
                transcripts_affected,
            )
        if dry_run:
            return {
                "success": True,
                "message": f"Dry run: would delete {len(to_delete)} duplicate article(s) from {transcripts_affected} transcript(s). No changes made.",
                "transcripts_affected": transcripts_affected,
                "articles_would_delete": len(to_delete),
                "deleted_article_ids": to_delete,
                "dry_run": True,
            }
        articles_deleted = 0
        art_deleted = 0
        for aid in to_delete:
            art_deleted += db.delete_art_by_article_id(aid)
            if db.delete_article_by_id(aid):
                articles_deleted += 1
        logger.info(f"Removed duplicate articles: {articles_deleted} articles, {art_deleted} art records; ids={to_delete}")
        return {
            "success": True,
            "message": f"Deleted {articles_deleted} duplicate article(s) from {transcripts_affected} transcript(s), and {art_deleted} linked art record(s).",
            "transcripts_affected": transcripts_affected,
            "articles_deleted": articles_deleted,
            "art_deleted": art_deleted,
            "deleted_article_ids": to_delete,
            "dry_run": False,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Remove duplicate articles failed: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Remove duplicate articles failed: {str(e)}",
        )


@router.post("/article/generate/{journalist}/{tone}/{article_type}/{youtube_id}")
def generate_article_from_strings(
    journalist: Journalist,
    tone: Tone,
    article_type: ArticleType,
    youtube_id: str,
    text_model: Optional[TextModel] = None,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Generate article from anchors using path parameters. Saves to database."""
    try:
        db = deps.database
        jm = deps.journalist_manager
        pipeline = deps.pipeline_service
        if not db or not jm or not pipeline:
            raise HTTPException(status_code=500, detail="Database not available")
        transcript_data, anchor_context, summary_bullets = _build_anchor_context_for_youtube_id(
            deps, youtube_id
        )
        llm_provider = None
        llm_model = None
        if text_model is not None:
            llm_provider, llm_model = resolve_text_model(text_model)
        journalist_classes = {
            Journalist.AURELIUS_STONE: AureliusStone,
            Journalist.FR_J1: FRJ1,
        }
        journalist_class = journalist_classes.get(journalist)
        if not journalist_class:
            available_journalists = [j.value for j in Journalist]
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Journalist '{journalist.value}' not implemented yet. Available journalists: {available_journalists}",
            )
        journalist_instance = journalist_class()
        base_context = journalist_instance.load_context(tone=tone, article_type=article_type)
        source_link_context = (
            "SOURCE LINK METADATA:\n"
            f"- youtube_id: {youtube_id}\n"
            f"- url_template: https://www.youtube.com/watch?v={youtube_id}&t=<SECONDS>s\n"
            "- Use this youtube_id; do not output UNKNOWN.\n"
        )
        full_context = (
            f"{base_context}\n\n"
            f"{source_link_context}\n"
            f"ANCHOR CONTEXT TO ANALYZE:\n{anchor_context}"
        )
        article_result = journalist_instance.generate_article(
            full_context,
            "",
            provider=llm_provider,
            model=llm_model,
            youtube_id=youtube_id,
        )
        journalist_data = jm.get_journalist(journalist_instance.FULL_NAME)
        if not journalist_data:
            jm.upsert_journalist(
                full_name=journalist_instance.FULL_NAME,
                first_name=journalist_instance.FIRST_NAME,
                last_name=journalist_instance.LAST_NAME,
                bio=journalist_instance.get_bio(),
                description=journalist_instance.get_description(),
            )
            journalist_data = jm.get_journalist(journalist_instance.FULL_NAME)
            if not journalist_data:
                raise HTTPException(status_code=500, detail=f"Failed to create or retrieve journalist '{journalist_instance.FULL_NAME}'")
        journalist_id = journalist_data["id"]
        transcript_id = transcript_data[0]
        committee = transcript_data[1]
        article_content = pipeline.append_ai_editors_note(
            repair_video_jump_links(article_result["content"]),
            pipeline.get_unresolved_audit_notes(youtube_id),
        )
        new_article_id = db.add_article(
            committee=committee,
            youtube_id=youtube_id,
            journalist_id=journalist_id,
            content=article_content,
            transcript_id=transcript_id,
            date=datetime.now().isoformat(),
            article_type=article_type.value,
            tone=tone.value,
            title=article_result.get("title", "Untitled Article"),
        )
        if summary_bullets:
            db.update_article_bullet_points(
                new_article_id,
                pipeline.format_bullets_as_html_list(summary_bullets),
            )
        inserted_article = db.get_article_by_id(new_article_id)
        if not inserted_article:
            raise HTTPException(
                status_code=500,
                detail=f"Article insert verification failed for article_id={new_article_id}",
            )
        logger.info(
            "Article generated successfully by %s using youtube_id %s (article_id=%s)",
            journalist_instance.NAME,
            youtube_id,
            new_article_id,
        )
        return {
            "journalist": journalist_instance.NAME,
            "article_id": new_article_id,
            "context": full_context,
            "title": article_result.get("title", "Untitled Article") if isinstance(article_result, dict) else "Untitled Article",
            "content": article_content,
            "transcript_id": transcript_id,
            "youtube_id": youtube_id,
            "anchor_context_length": len(anchor_context),
            "summary_bullets_count": len(summary_bullets),
            "text_model": text_model.value if text_model else None,
        }
    except ArticleGenerationError as e:
        logger.warning("Article generation rejected: %s", e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to generate article: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to generate article: {str(e)}")


@router.post("/article/create/preview")
def preview_article(
    # Query(...) marks this as a URL query param (?youtube_id=...) not a JSON body field,
    # and the description shows up in Swagger at /docs. ... means required.
    youtube_id: str = Query(
        ...,
        description=(
            "YouTube video id (11 characters). Must already exist in the "
            "transcripts table with non-empty content — queue membership is "
            "not enough. Fetch first via GET /transcript/fetch/{youtube_id} "
            "if needed."
        ),
    ),
    additional_context: str = "",
    journalist: Journalist = Journalist.FR_J1,
    tone: Tone = Tone.PROFESSIONAL,
    article_type: ArticleType = ArticleType.SEQUENTIAL_NEWS,
    extractor: Extractor = Extractor.GEMMA_NYE,
    extractor_text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_PRO,
        description=(
            "Text model used by the extractor stage when converting the "
            "transcript into anchors. Must resolve to a Gemini model. Same "
            "parameter and default as POST /pipeline/run. Extraction is "
            "in-memory only; nothing is written to the database."
        ),
    ),
    journalist_text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_PRO,
        description=(
            "Text model used by the journalist to write the article body. "
            "Same parameter and default as POST /pipeline/run."
        ),
    ),
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Preview article generation — returns JSON only; does not write to the database.

    Requires a stored transcript: ``youtube_id`` must already exist in the
    ``transcripts`` table with non-empty ``content``. Queue membership is not
    enough — fetch first via ``GET /transcript/fetch/{youtube_id}`` if needed.

    Extracts anchors in memory and generates an article for the given
    ``youtube_id``. Response includes ``article_title``, ``article_content``,
    and related metadata with ``persisted: false``. Neither anchors nor the
    article are inserted into SQLite; use the pipeline write endpoints to persist.
    """
    try:
        pipeline = deps.pipeline_service
        if not pipeline:
            raise HTTPException(status_code=500, detail="Pipeline service not available")

        youtube_id = (youtube_id or "").strip()
        if not youtube_id:
            raise HTTPException(status_code=400, detail="youtube_id is required")

        try:
            resolved_extractor_model = resolve_gemini_text_model(
                extractor_text_model, field_name="extractor_text_model"
            )
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

        extraction_result = pipeline.run_extract_anchors(
            youtube_id,
            extractor=extractor,
            text_model=resolved_extractor_model,
            persist=False,
        )
        if not extraction_result.get("success"):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    "Anchor extraction failed: "
                    f"{extraction_result.get('error') or extraction_result.get('message')}"
                ),
            )

        transcript_data, anchor_context, summary_bullets = _build_anchor_context_for_youtube_id(
            deps, youtube_id, extraction_result=extraction_result
        )
        llm_provider, llm_model = resolve_text_model(journalist_text_model)
        journalist_classes = {Journalist.AURELIUS_STONE: AureliusStone, Journalist.FR_J1: FRJ1}
        journalist_class = journalist_classes.get(journalist)
        if not journalist_class:
            available_journalists = [j.value for j in Journalist]
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Journalist '{journalist.value}' not implemented yet. Available journalists: {available_journalists}",
            )
        journalist_instance = journalist_class()
        base_context = journalist_instance.load_context(tone=tone, article_type=article_type)
        source_link_context = (
            "SOURCE LINK METADATA:\n"
            f"- youtube_id: {youtube_id}\n"
            f"- url_template: https://www.youtube.com/watch?v={youtube_id}&t=<SECONDS>s\n"
            "- Use this youtube_id; do not output UNKNOWN.\n"
        )
        full_context = (
            f"{base_context}\n\n"
            f"{source_link_context}\n"
            f"ANCHOR CONTEXT TO ANALYZE:\n{anchor_context}"
        )
        article_result = journalist_instance.generate_article(
            full_context,
            additional_context,
            provider=llm_provider,
            model=llm_model,
            youtube_id=youtube_id,
        )
        article_content = (
            pipeline.append_ai_editors_note(
                repair_video_jump_links(article_result["content"]),
                extraction_result.get("unresolved_audit_notes") or [],
            )
            if isinstance(article_result, dict)
            else article_result
        )
        logger.info(
            "Article preview generated by %s using youtube_id %s (not persisted)",
            journalist_instance.NAME,
            youtube_id,
        )
        return {
            "journalist": journalist_instance.NAME,
            "context": full_context,
            "article_title": article_result.get("title", "Untitled Article") if isinstance(article_result, dict) else "Untitled Article",
            "article_content": article_content,
            "transcript_id": transcript_data[0],
            "youtube_id": youtube_id,
            "anchor_context_length": len(anchor_context),
            "summary_bullets_count": len(summary_bullets),
            "summary_bullets": summary_bullets,
            "extractor": extractor.value,
            "extractor_text_model": extractor_text_model.value if extractor_text_model else None,
            "journalist_text_model": (
                journalist_text_model.value if journalist_text_model else None
            ),
            "persisted": False,
            "extraction_run_id": extraction_result.get("run_id"),
        }
    except ArticleGenerationError as e:
        logger.warning("Article generation rejected: %s", e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to generate article: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate article: {str(e)}",
        )


@router.post("/article/write/{amount_of_articles}")
async def bulk_generate_articles(
    amount_of_articles: int,
    journalist: Journalist = Journalist.FR_J1,
    tone: Tone = Tone.PROFESSIONAL,
    article_type: ArticleType = ArticleType.SEQUENTIAL_NEWS,
    text_model: Optional[TextModel] = Query(
        default=TextModel.GEMINI_2_5_PRO,
        description=(
            "Text model used by the journalist stage to write article body content "
            "from extracted anchors."
        ),
    ),
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Bulk generate articles from existing transcripts."""
    try:
        if not deps.database:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database not available",
            )
        pipeline = deps.pipeline_service
        if not pipeline:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Pipeline service not available",
            )
        logger.info(
            f"Starting bulk article generation: {amount_of_articles} articles, "
            f"journalist={journalist.value}, tone={tone.value}, type={article_type.value}"
        )
        return await pipeline.run_bulk_write_articles(
            amount_of_articles,
            journalist,
            tone,
            article_type,
            text_model=text_model,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Bulk article generation failed: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Bulk article generation failed: {str(e)}",
        )


@router.put("/articles/{article_id}")
async def update_article(
    article_id: str,
    request: CreateArticleRequest,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Update an existing article (full update)."""
    try:
        articles_db = deps.articles_db
        if article_id not in articles_db:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Article with ID {article_id} not found",
            )
        article = articles_db[article_id]
        ag = deps.article_generator
        if not ag:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Article generator not available")
        if request.context is not None:
            article["context"] = request.context
        if request.prompt is not None:
            article["prompt"] = request.prompt
        if request.article_type is not None:
            article["article_type"] = request.article_type.value
        if request.tone is not None:
            article["tone"] = request.tone.value
        if request.committee is not None:
            article["committee"] = request.committee
        if any([request.context, request.prompt, request.article_type, request.tone, request.committee]):
            try:
                new_content = ag.write_article(
                    context=article["context"],
                    prompt=article["prompt"],
                    article_type=ArticleType(article["article_type"]),
                    tone=Tone(article["tone"]),
                )
                article["content"] = new_content
            except Exception as e:
                logger.warning(f"Failed to regenerate content: {str(e)}")
        article["updated_at"] = datetime.now().isoformat()
        logger.info(f"Article {article_id} updated successfully")
        return {"message": "Article updated successfully", "article": article}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to update article {article_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update article: {str(e)}",
        )


@router.patch("/articles/{article_id}")
async def partial_update_article(
    article_id: str,
    request: PartialUpdateRequest,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Partially update an existing article."""
    try:
        articles_db = deps.articles_db
        if article_id not in articles_db:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Article with ID {article_id} not found",
            )
        article = articles_db[article_id]
        ag = deps.article_generator
        if not ag:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Article generator not available")
        if request.context is not None:
            article["context"] = request.context
        if request.prompt is not None:
            article["prompt"] = request.prompt
        if request.article_type is not None:
            article["article_type"] = request.article_type.value
        if request.tone is not None:
            article["tone"] = request.tone.value
        if request.committee is not None:
            article["committee"] = request.committee
        if any([request.context, request.prompt, request.article_type, request.tone, request.committee]):
            try:
                new_content = ag.write_article(
                    context=article["context"],
                    prompt=article["prompt"],
                    article_type=ArticleType(article["article_type"]),
                    tone=Tone(article["tone"]),
                )
                article["content"] = new_content
            except Exception as e:
                logger.warning(f"Failed to regenerate content: {str(e)}")
        article["updated_at"] = datetime.now().isoformat()
        logger.info(f"Article {article_id} partially updated successfully")
        return {"message": "Article partially updated successfully", "article": article}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to partially update article {article_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to partially update article: {str(e)}",
        )


@router.patch("/article/{article_id}/bullet-points")
def generate_article_bullet_points(
    article_id: int,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Generate and save bullet points for an existing article."""
    db = deps.database
    if not db:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database not available",
        )
    article = db.get_article_by_id(article_id)
    if not article:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Article {article_id} not found",
        )
    journalist = AureliusStone()
    result = journalist.generate_bullet_points(
        article["content"], youtube_id=article.get("youtube_id")
    )
    if result.get("error"):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=result["error"],
        )
    success = db.update_article_bullet_points(article_id, result["bullet_points"])
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update article",
        )
    return {"article_id": article_id, "bullet_points": result["bullet_points"]}


@router.post("/bullet-points/generate/batch/{amount_of_articles}")
def generate_all_bullet_points(
    amount_of_articles: int,
    deps: AppDependencies = Depends(AppDependencies),
) -> Dict[str, Any]:
    """Generate bullet points for all articles that don't have them."""
    if not deps.database:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database not available",
        )
    pipeline = deps.pipeline_service
    if not pipeline:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Pipeline service not available",
        )
    return pipeline.run_bullet_points_batch(amount_of_articles)
