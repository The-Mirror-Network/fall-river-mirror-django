from ninja import Router

from app.data.enum_classes import TextLLMProvider
from api.ops.bridge import call_handler, wordpress_gone

router = Router(tags=["editor"])


@router.post("/editor/article/by-youtube/{youtube_id}/fact-check")
def editor_fact_check(
    request,
    youtube_id: str,
    provider: TextLLMProvider = TextLLMProvider.XAI,
):
    from app.routers.editor import fact_check_article_by_youtube

    return call_handler(
        fact_check_article_by_youtube,
        youtube_id=youtube_id,
        provider=provider,
    )


@router.post("/editor/article/by-youtube/{youtube_id}/swap-to-wordpress")
def editor_swap_wp(request, youtube_id: str):
    wordpress_gone()


@router.post("/editor/article/by-youtube/{youtube_id}/sync-body-to-wordpress")
def editor_sync_wp(request, youtube_id: str):
    wordpress_gone()
