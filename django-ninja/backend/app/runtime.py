"""Shared pipeline services for Django Ninja HTTP (and leftover FastAPI).

A pipeline write goes to the same Postgres the newspaper reads. Construct
once per process via :func:`get_runtime`.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

logger = logging.getLogger(__name__)

_RUNTIME: Any = None


def get_runtime():
    """Return the process-wide service bundle, building it on first call."""
    global _RUNTIME
    if _RUNTIME is None:
        _RUNTIME = _build_runtime()
    return _RUNTIME


def _build_runtime():
    from app import ArticleGenerator, TranscriptManager
    from app.agent_kit.agents.extractors.gemma_nye import GemmaNye
    from app.agent_kit.agents.journalists.aurelius_stone import AureliusStone
    from app.agent_kit.agents.journalists.fr_j1 import FRJ1
    from app.data.anchor_manager import AnchorManager
    from app.data.create_database import open_app_database
    from app.data.enum_manager import DatabaseSync
    from app.data.journalist_manager import JournalistManager
    from app.services.image_service import ImageService
    from app.services.pipeline_service import PipelineService
    from app.services.wordpress_sync_service import WordPressSyncService

    try:
        database = open_app_database()
        logger.info(
            "Database initialized (path/backend=%s)",
            getattr(database, "db_path", "?"),
        )
    except Exception as e:
        logger.error("Failed to initialize database: %s", e)
        database = None

    journalist_manager = None
    if database:
        db_sync = DatabaseSync(database)
        db_sync.sync_all_enums()
        journalist_manager = JournalistManager(database)
        aurelius = AureliusStone()
        frj1 = FRJ1()
        journalist_manager.upsert_journalist(
            full_name=aurelius.FULL_NAME,
            first_name=aurelius.FIRST_NAME,
            last_name=aurelius.LAST_NAME,
            bio=aurelius.get_bio(),
            description=aurelius.get_description(),
        )
        journalist_manager.upsert_journalist(
            full_name=frj1.FULL_NAME,
            first_name=frj1.FIRST_NAME,
            last_name=frj1.LAST_NAME,
            bio=frj1.get_bio(),
            description=frj1.get_description(),
        )
        logger.info("Journalist initialization completed")

    transcript_manager = TranscriptManager(database)
    article_generator = ArticleGenerator()
    image_service = ImageService()
    wordpress_sync_service = WordPressSyncService(database)
    anchor_manager = AnchorManager(database) if database else None
    gemma_extractor = GemmaNye()
    pipeline_service = PipelineService(
        database=database,
        transcript_manager=transcript_manager,
        journalist_manager=journalist_manager,
        image_service=image_service,
        anchor_manager=anchor_manager,
        gemma_extractor=gemma_extractor,
    )
    return SimpleNamespace(
        database=database,
        transcript_manager=transcript_manager,
        article_generator=article_generator,
        journalist_manager=journalist_manager,
        articles_db={},
        image_service=image_service,
        wordpress_sync_service=wordpress_sync_service,
        anchor_manager=anchor_manager,
        gemma_extractor=gemma_extractor,
        pipeline_service=pipeline_service,
    )
