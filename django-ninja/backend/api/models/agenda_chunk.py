from django.db import models
from pgvector.django import HnswIndex, VectorField

from api.models.category import Category
from api.rag_constants import EMBEDDING_DIMENSIONS


class AgendaChunk(models.Model):
    """One page/token window from an official agenda PDF."""

    source_path = models.TextField()
    meeting_date = models.TextField(blank=True, default="")
    committee = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agenda_chunks",
    )
    page_number = models.IntegerField(null=True, blank=True)
    chunk_index = models.IntegerField()
    text = models.TextField()
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS, null=True, blank=True)
    embedded_at = models.DateTimeField(null=True, blank=True)
    embedding_model = models.TextField(blank=True, default="")

    class Meta:
        db_table = "agenda_chunks"
        ordering = ["source_path", "chunk_index"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_path", "chunk_index"],
                name="agenda_chunks_source_chunk_index_uniq",
            ),
        ]
        indexes = [
            HnswIndex(
                name="agenda_embedding_hnsw",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]

    def __str__(self) -> str:
        return f"AgendaChunk {self.pk}: {self.text[:60]}"
