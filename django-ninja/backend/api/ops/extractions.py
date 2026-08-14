from typing import Optional

from ninja import Router

from app.data.enum_classes import Extractor, TextModel
from api.ops.bridge import call_handler

router = Router(tags=["extractions"])


@router.post("/extract/anchors/{youtube_id}")
def extract_anchors_route(
    request,
    youtube_id: str,
    extractor: Extractor = Extractor.GEMMA_NYE,
    extractor_text_model: Optional[TextModel] = None,
):
    from app.routers.extractions import extract_anchors

    return call_handler(
        extract_anchors,
        youtube_id=youtube_id,
        extractor=extractor,
        extractor_text_model=extractor_text_model,
        text_model=None,
    )
