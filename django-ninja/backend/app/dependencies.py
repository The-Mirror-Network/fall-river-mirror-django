"""
Dependency injection container (OOP). Exposes app.state-backed dependencies
as properties for use in route handlers via Depends(AppDependencies).
"""

from typing import Any, Dict, Optional

from fastapi import Request

from app import ArticleGenerator, TranscriptManager
from app.agent_kit.agents.extractors.gemma_nye import GemmaNye
from app.data.anchor_manager import AnchorManager
from app.data.create_database import Database
from app.data.journalist_manager import JournalistManager


class AppDependencies:
    """
    Holds request-scoped access to app.state (database, managers, services).
    FastAPI injects one instance per request when using Depends(AppDependencies).
    Django Ninja constructs ``AppDependencies()`` with no request and reads
    :func:`app.runtime.get_runtime`.
    """

    def __init__(self, request: Request) -> None:
        self._request = request
        self._runtime = None

    @classmethod
    def from_runtime(cls) -> "AppDependencies":
        """Django Ninja (no FastAPI Request) — same services as leftover FastAPI."""
        obj = object.__new__(cls)
        obj._request = None
        from app.runtime import get_runtime

        obj._runtime = get_runtime()
        return obj

    def _attr(self, name: str, default: Any = None) -> Any:
        if self._runtime is not None:
            return getattr(self._runtime, name, default)
        return getattr(self._request.app.state, name, default)

    @property
    def database(self) -> Optional[Database]:
        return self._attr("database")

    @property
    def transcript_manager(self) -> Optional[TranscriptManager]:
        return self._attr("transcript_manager")

    @property
    def article_generator(self) -> Optional[ArticleGenerator]:
        return self._attr("article_generator")

    @property
    def journalist_manager(self) -> Optional[JournalistManager]:
        return self._attr("journalist_manager")

    @property
    def articles_db(self) -> Dict[str, Any]:
        return self._attr("articles_db", {})

    @property
    def wordpress_sync_service(self) -> Optional[Any]:
        return self._attr("wordpress_sync_service")

    @property
    def pipeline_service(self) -> Optional[Any]:
        return self._attr("pipeline_service")

    @property
    def image_service(self) -> Optional[Any]:
        return self._attr("image_service")

    @property
    def anchor_manager(self) -> Optional[AnchorManager]:
        return self._attr("anchor_manager")

    @property
    def gemma_extractor(self) -> Optional[GemmaNye]:
        return self._attr("gemma_extractor")
