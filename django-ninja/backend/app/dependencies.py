"""Service lookup for route handlers.

Django Ninja builds one instance per call from :func:`app.runtime.get_runtime`.
"""

from typing import Any, Dict, Optional

from app import ArticleGenerator, TranscriptManager
from app.agent_kit.agents.extractors.gemma_nye import GemmaNye
from app.data.anchor_manager import AnchorManager
from app.data.create_database import Database
from app.data.journalist_manager import JournalistManager


class AppDependencies:
    """Database, managers, and pipeline services for the current process."""

    def __init__(self) -> None:
        from app.runtime import get_runtime

        self._runtime = get_runtime()

    @classmethod
    def from_runtime(cls) -> "AppDependencies":
        return cls()

    def _attr(self, name: str, default: Any = None) -> Any:
        return getattr(self._runtime, name, default)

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
