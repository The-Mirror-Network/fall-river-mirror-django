"""Mount pipeline HTTP the same way FastAPI did: one router per domain, tagged."""

from ninja import NinjaAPI

from api.ops import (
    articles,
    comics,
    crawler,
    editor,
    extractions,
    images,
    journalist,
    pipeline,
    pipeline_debug_logs,
    queue,
    storylines,
    storylines_public,
    transcripts,
)


def register_ops(api: NinjaAPI) -> None:
    api.add_router("", pipeline.router)
    api.add_router("", queue.router)
    api.add_router("", transcripts.router)
    api.add_router("", articles.router)
    api.add_router("", images.router)
    api.add_router("", comics.router)
    # Public path must register before /storylines/{id}/… so "public" is not
    # captured as a storyline_id string.
    api.add_router("", storylines_public.router)
    api.add_router("", storylines.router)
    api.add_router("", extractions.router)
    api.add_router("", editor.router)
    api.add_router("", crawler.router)
    api.add_router("", journalist.router)
    api.add_router("", pipeline_debug_logs.router)
