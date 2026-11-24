from django.db import models
from pgvector.django import HnswIndex, VectorField

from api.models.category import Category
from api.models.transcript import Transcript
from api.rag_constants import EMBEDDING_DIMENSIONS


class TranscriptChunk(models.Model):
    """One sliding-window / timestamp block from a transcript, plus its vector."""

    transcript = models.ForeignKey(
        Transcript,
        on_delete=models.CASCADE,
        related_name="chunks",
    )
    chunk_index = models.IntegerField()
    text = models.TextField()
    start_char = models.IntegerField(null=True, blank=True)
    end_char = models.IntegerField(null=True, blank=True)
    start_seconds = models.FloatField(null=True, blank=True)
    end_seconds = models.FloatField(null=True, blank=True)
    meeting_date = models.TextField(blank=True, default="")
    committee = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="transcript_chunks",
    )
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS, null=True, blank=True)
    embedded_at = models.DateTimeField(null=True, blank=True)
    embedding_model = models.TextField(blank=True, default="")

    class Meta:
        db_table = "transcript_chunks"
        ordering = ["transcript_id", "chunk_index"]
        constraints = [
            models.UniqueConstraint(
                fields=["transcript", "chunk_index"],
                name="transcript_chunks_transcript_chunk_index_uniq",
            ),
        ]
        indexes = [
            HnswIndex(
                name="transcript_embedding_hnsw",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]

    def __str__(self) -> str:
        return f"TranscriptChunk {self.pk}: {self.text[:60]}"
