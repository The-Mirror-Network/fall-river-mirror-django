from ninja import Router

from app.data.enum_classes import Journalist
from api.ops.bridge import call_handler

router = Router(tags=["transcripts"])


@router.get("/transcripts/count")
def transcripts_count(request):
    from app.routers.transcripts import get_transcript_count

    return call_handler(get_transcript_count)


@router.get("/transcript/fetch/{youtube_id}")
def transcript_fetch(request, youtube_id: str):
    from app.routers.transcripts import get_transcript_endpoint

    return call_handler(get_transcript_endpoint, youtube_id=youtube_id)


@router.delete("/transcript/delete/{transcript_id}")
def transcript_delete(request, transcript_id: int):
    from app.routers.transcripts import delete_transcript_endpoint

    return call_handler(delete_transcript_endpoint, transcript_id=transcript_id)


@router.post("/transcript/fetch/{amount}")
def transcript_bulk_fetch(request, amount: int, auto_build: bool = True):
    from app.routers.transcripts import bulk_fetch_transcripts

    return call_handler(bulk_fetch_transcripts, amount=amount, auto_build=auto_build)


@router.get("/transcripts/without-articles")
def transcripts_without_articles(request):
    from app.routers.transcripts import get_transcripts_without_articles

    return call_handler(get_transcripts_without_articles)


@router.get("/transcripts/pending/{journalist}")
def transcripts_pending(request, journalist: Journalist):
    from app.routers.transcripts import get_pending_transcripts

    return call_handler(get_pending_transcripts, journalist=journalist)
