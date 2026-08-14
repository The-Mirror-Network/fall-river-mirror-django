from ninja import Router

from api.ops.bridge import call_handler

router = Router(tags=["crawler"])


@router.get("/yt_crawler/{video_id}")
def yt_crawler(request, video_id: str):
    from app.routers.crawler import yt_crawler_endpoint

    return call_handler(yt_crawler_endpoint, video_id=video_id)
