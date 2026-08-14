"""Mount pipeline HTTP the same way FastAPI did: one router per domain, tagged."""

from ninja import NinjaAPI

from api.ops import (
    articles,
    crawler,
    editor,
    extractions,
    images,
    journalist,
    pipeline,
    queue,
    transcripts,
    wordpress,
)


def register_ops(api: NinjaAPI) -> None:
    api.add_router("", pipeline.router)
    api.add_router("", queue.router)
    api.add_router("", transcripts.router)
    api.add_router("", articles.router)
    api.add_router("", images.router)
    api.add_router("", extractions.router)
    api.add_router("", editor.router)
    api.add_router("", crawler.router)
    api.add_router("", journalist.router)
    api.add_router("", wordpress.router)
