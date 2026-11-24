"""Persist embeddings onto RAG rows."""

from __future__ import annotations

from django.utils import timezone

from api.embeddings import embed_texts, embedding_model
from api.models import AgendaChunk, Anchor, Article, MeetingMinuteChunk, TranscriptChunk
from api.rag_constants import (
    SOURCE_AGENDAS,
    SOURCE_ANCHORS,
    SOURCE_ARTICLES,
    SOURCE_MINUTES,
    SOURCE_TRANSCRIPTS,
)

BATCH = 64

_MODELS = {
    SOURCE_ANCHORS: Anchor,
    SOURCE_ARTICLES: Article,
    SOURCE_TRANSCRIPTS: TranscriptChunk,
    SOURCE_MINUTES: MeetingMinuteChunk,
    SOURCE_AGENDAS: AgendaChunk,
}


def _text_for(row) -> str:
    if isinstance(row, Anchor):
        return row.text_to_embed or row.anchor_text or ""
    if isinstance(row, Article):
        return row.text_to_embed()
    return row.text or ""


def embed_queryset(qs, *, reembed: bool = False) -> int:
    if not reembed:
        qs = qs.filter(embedding__isnull=True)
    rows = []
    for row in qs.order_by("id"):
        if not _text_for(row).strip():
            continue
        rows.append(row)
    updated = 0
    model_name = embedding_model()
    now = timezone.now()
    for start in range(0, len(rows), BATCH):
        batch = rows[start : start + BATCH]
        texts = [_text_for(row) for row in batch]
        vectors = embed_texts(texts)
        for row, vector in zip(batch, vectors, strict=True):
            row.embedding = vector
            row.embedded_at = now
            row.embedding_model = model_name
            if isinstance(row, Anchor):
                row.embedding_id = str(row.pk)
        fields = ["embedding", "embedded_at", "embedding_model"]
        if batch and isinstance(batch[0], Anchor):
            fields.append("embedding_id")
        type(batch[0]).objects.bulk_update(batch, fields)
        updated += len(batch)
    return updated


def embed_source(source: str, *, reembed: bool = False, limit: int | None = None) -> int:
    model = _MODELS[source]
    qs = model.objects.all()
    if limit is not None:
        qs = qs.order_by("id")[:limit]
        # Slice is a list-like queryset; re-wrap for filter in embed_queryset
        ids = list(qs.values_list("pk", flat=True))
        qs = model.objects.filter(pk__in=ids)
    return embed_queryset(qs, reembed=reembed)
