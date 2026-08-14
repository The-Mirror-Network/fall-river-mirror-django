from typing import Optional

from ninja import Router

from app.data.enum_classes import (
    ArticleType,
    CreateArticleRequest,
    Extractor,
    Journalist,
    PartialUpdateRequest,
    TextModel,
    Tone,
)
from api.ops.bridge import call_handler

router = Router(tags=["articles"])


@router.post("/articles/strip-h1-tags")
def articles_strip_h1(request):
    from app.routers.articles import strip_h1_tags_from_articles

    return call_handler(strip_h1_tags_from_articles)


@router.post("/articles/strip-fall-river-from-titles")
def articles_strip_fall_river(request):
    from app.routers.articles import strip_fall_river_from_titles

    return call_handler(strip_fall_river_from_titles)


@router.delete("/article/{article_id}")
def article_delete(request, article_id: int):
    from app.routers.articles import delete_article_endpoint

    return call_handler(delete_article_endpoint, article_id=article_id)


@router.delete("/articles/remove-duplicate-per-transcript")
def articles_remove_duplicates(request):
    from app.routers.articles import remove_duplicate_articles_per_transcript

    return call_handler(remove_duplicate_articles_per_transcript)


@router.post("/article/generate/{journalist}/{tone}/{article_type}/{youtube_id}")
def article_generate(
    request,
    journalist: Journalist,
    tone: Tone,
    article_type: ArticleType,
    youtube_id: str,
    text_model: Optional[TextModel] = None,
):
    from app.routers.articles import generate_article_from_strings

    return call_handler(
        generate_article_from_strings,
        journalist=journalist,
        tone=tone,
        article_type=article_type,
        youtube_id=youtube_id,
        text_model=text_model,
    )


@router.post("/article/create/preview")
def article_preview(
    request,
    youtube_id: str,
    additional_context: str = "",
    journalist: Journalist = Journalist.FR_J1,
    tone: Tone = Tone.PROFESSIONAL,
    article_type: ArticleType = ArticleType.SEQUENTIAL_NEWS,
    extractor: Extractor = Extractor.GEMMA_NYE,
    extractor_text_model: Optional[TextModel] = TextModel.GEMINI_2_5_PRO,
    journalist_text_model: Optional[TextModel] = TextModel.GEMINI_2_5_PRO,
):
    from app.routers.articles import preview_article

    return call_handler(
        preview_article,
        youtube_id=youtube_id,
        additional_context=additional_context,
        journalist=journalist,
        tone=tone,
        article_type=article_type,
        extractor=extractor,
        extractor_text_model=extractor_text_model,
        journalist_text_model=journalist_text_model,
    )


@router.post("/article/write/{amount_of_articles}")
def article_write_bulk(
    request,
    amount_of_articles: int,
    journalist: Journalist = Journalist.FR_J1,
    tone: Tone = Tone.PROFESSIONAL,
    article_type: ArticleType = ArticleType.SEQUENTIAL_NEWS,
    text_model: Optional[TextModel] = TextModel.GEMINI_2_5_PRO,
):
    from app.routers.articles import bulk_generate_articles

    return call_handler(
        bulk_generate_articles,
        amount_of_articles=amount_of_articles,
        journalist=journalist,
        tone=tone,
        article_type=article_type,
        text_model=text_model,
    )


@router.put("/articles/{article_id}")
def article_update(request, article_id: str, payload: CreateArticleRequest):
    from app.routers.articles import update_article

    return call_handler(update_article, article_id=article_id, request=payload)


@router.patch("/articles/{article_id}")
def article_partial_update(request, article_id: str, payload: PartialUpdateRequest):
    from app.routers.articles import partial_update_article

    return call_handler(partial_update_article, article_id=article_id, request=payload)


@router.patch("/article/{article_id}/bullet-points")
def article_bullet_points(request, article_id: int):
    from app.routers.articles import generate_article_bullet_points

    return call_handler(generate_article_bullet_points, article_id=article_id)


@router.post("/bullet-points/generate/batch/{amount_of_articles}")
def article_bullet_points_batch(request, amount_of_articles: int):
    from app.routers.articles import generate_all_bullet_points

    return call_handler(generate_all_bullet_points, amount_of_articles=amount_of_articles)
