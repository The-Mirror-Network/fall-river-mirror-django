from typing import Optional

from ninja import Router

from api.ops.bridge import call_handler

router = Router(tags=["queue"])


@router.post("/queue/build")
def queue_build(request, limit: int = 5, channel_url: Optional[str] = None):
    from api.routes.queue import build_video_queue, enforce_queue_build_rate_limit

    enforce_queue_build_rate_limit()
    return call_handler(build_video_queue, limit=limit, channel_url=channel_url)


@router.post("/queue/cleanup")
def queue_cleanup(request):
    from api.routes.queue import cleanup_video_queue

    return call_handler(cleanup_video_queue)


@router.get("/queue/stats")
def queue_stats(request):
    from api.routes.queue import get_queue_stats

    return call_handler(get_queue_stats)


@router.delete("/queue/clear")
def queue_clear(request):
    from api.routes.queue import clear_video_queue

    return call_handler(clear_video_queue)
