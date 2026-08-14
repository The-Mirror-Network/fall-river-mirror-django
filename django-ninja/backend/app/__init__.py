"""Fall River Mirror application package.

Heavy imports are lazy so lightweight modules (e.g. ``app.data.taxonomies``)
can load inside the Django API container without FastAPI installed.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "TranscriptManager",
    "ContextManager",
    "ArticleGenerator",
]


def __getattr__(name: str) -> Any:
    if name == "TranscriptManager":
        from .data.transcript_manager import TranscriptManager

        return TranscriptManager
    if name == "ContextManager":
        from .agent_kit.utility_classes.context_manager import ContextManager

        return ContextManager
    if name == "ArticleGenerator":
        from .agent_kit.utility_classes.article_generator import ArticleGenerator

        return ArticleGenerator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
