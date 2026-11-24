"""OpenAI embeddings for pgvector rows."""

from __future__ import annotations

import os
from typing import Sequence

from django.conf import settings

from api.rag_constants import DEFAULT_EMBEDDING_MODEL, EMBEDDING_DIMENSIONS


class EmbeddingError(Exception):
    """Raised when the embedding provider cannot return vectors."""


def embedding_model() -> str:
    return getattr(settings, "EMBEDDING_MODEL", None) or os.environ.get(
        "EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL
    )


def embedding_dimensions() -> int:
    return int(
        getattr(settings, "EMBEDDING_DIM", None)
        or os.environ.get("EMBEDDING_DIM", EMBEDDING_DIMENSIONS)
    )


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """Return one vector per input string (empty strings become zero vectors)."""
    if not texts:
        return []
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise EmbeddingError("OPENAI_API_KEY is not set")

    from openai import OpenAI

    client = OpenAI(api_key=api_key)
    payload = [text if (text or "").strip() else " " for text in texts]
    try:
        response = client.embeddings.create(model=embedding_model(), input=payload)
    except Exception as exc:  # noqa: BLE001 — surface provider errors as EmbeddingError
        raise EmbeddingError(str(exc)) from exc
    by_index = {item.index: item.embedding for item in response.data}
    return [list(by_index[i]) for i in range(len(payload))]


def embed_query(text: str) -> list[float]:
    vectors = embed_texts([text])
    if not vectors:
        raise EmbeddingError("empty embedding response")
    return vectors[0]
