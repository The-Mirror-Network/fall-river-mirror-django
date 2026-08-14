from typing import Optional

from ninja import Router

from app.data.enum_classes import (
    ArticleType,
    Artist,
    Extractor,
    ImageModel,
    Journalist,
    PipelineQueueMode,
    TextModel,
    Tone,
)
from api.ops.bridge import call_handler

router = Router(tags=["pipeline"])


@router.post("/pipeline/run")
def pipeline_run(
    request,
    amount: int,
    channel_url: Optional[str] = None,
    queue_mode: PipelineQueueMode = PipelineQueueMode.USE_WHISPER,
    auto_build: bool = True,
    journalist: Journalist = Journalist.FR_J1,
    tone: Tone = Tone.PROFESSIONAL,
    article_type: ArticleType = ArticleType.SEQUENTIAL_NEWS,
    extractor: Extractor = Extractor.GEMMA_NYE,
    artist: Artist = Artist.FRA1,
    extractor_text_model: Optional[TextModel] = TextModel.GEMINI_2_5_PRO,
    journalist_text_model: Optional[TextModel] = TextModel.GEMINI_2_5_PRO,
    image_model: Optional[ImageModel] = ImageModel.GPT_IMAGE_1,
    snippet_text_model: Optional[TextModel] = TextModel.GEMINI_2_5_FLASH,
    sync_to_wordpress: bool = False,
):
    from app.routers.pipeline import run_data_pipeline

    return call_handler(
        run_data_pipeline,
        amount=amount,
        channel_url=channel_url,
        queue_mode=queue_mode,
        auto_build=auto_build,
        journalist=journalist,
        tone=tone,
        article_type=article_type,
        extractor=extractor,
        artist=artist,
        extractor_text_model=extractor_text_model,
        journalist_text_model=journalist_text_model,
        image_model=image_model,
        snippet_text_model=snippet_text_model,
        sync_to_wordpress=sync_to_wordpress,
    )


@router.post("/pipeline/regenerate/{amount}")
def pipeline_regenerate(
    request,
    amount: int,
    journalist: Journalist = Journalist.FR_J1,
    tone: Tone = Tone.PROFESSIONAL,
    article_type: ArticleType = ArticleType.SEQUENTIAL_NEWS,
    extractor: Extractor = Extractor.GEMMA_NYE,
    extractor_text_model: Optional[TextModel] = TextModel.GEMINI_2_5_PRO,
    journalist_text_model: Optional[TextModel] = TextModel.GEMINI_2_5_PRO,
    artist: Artist = Artist.FRA1,
    image_model: Optional[ImageModel] = ImageModel.GPT_IMAGE_1,
    snippet_text_model: Optional[TextModel] = TextModel.GEMINI_2_5_FLASH,
    sync_to_wordpress: bool = False,
):
    from app.routers.pipeline import regenerate_articles_from_anchors

    return call_handler(
        regenerate_articles_from_anchors,
        amount=amount,
        journalist=journalist,
        tone=tone,
        article_type=article_type,
        extractor=extractor,
        extractor_text_model=extractor_text_model,
        journalist_text_model=journalist_text_model,
        artist=artist,
        image_model=image_model,
        snippet_text_model=snippet_text_model,
        sync_to_wordpress=sync_to_wordpress,
    )
