from django.db import models
from pgvector.django import HnswIndex, VectorField

from api.models.transcript import Transcript
from api.rag_constants import EMBEDDING_DIMENSIONS


class Anchor(models.Model):
    """RAG-ready chunk from an extractor pass (factual anchor or executive-summary bullet)."""

    transcript = models.ForeignKey(
        Transcript,
        to_field="youtube_id",
        db_column="youtube_id",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="anchors",
    )
    run_id = models.TextField(db_index=True)
    doc_type = models.TextField()
    timestamp_string = models.TextField(blank=True, default="")
    timestamp_seconds = models.IntegerField(null=True, blank=True)
    anchor_headline = models.TextField(blank=True, default="")
    anchor_text = models.TextField()
    has_official_vote = models.BooleanField(default=False)
    has_official_roll_call = models.BooleanField(default=False)
    has_voting_roll_call = models.BooleanField(default=False)
    has_attendance_roll_call = models.BooleanField(default=False)
    roll_call_type = models.TextField(default="none")
    fact_check_note = models.TextField(blank=True, default="")
    text_to_embed = models.TextField()
    extractor_name = models.TextField()
    model = models.TextField(blank=True, default="")
    created_at = models.DateTimeField()
    embedded_at = models.DateTimeField(null=True, blank=True)
    embedding_id = models.TextField(blank=True, default="")
    embedding_model = models.TextField(blank=True, default="")
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS, null=True, blank=True)

    class Meta:
        db_table = "anchors"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["transcript", "run_id"]),
            HnswIndex(
                name="anchors_embedding_hnsw",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]

    def __str__(self) -> str:
        label = self.anchor_headline or self.anchor_text[:60]
        return f"Anchor {self.pk}: {label}"

    @property
    def youtube_id(self) -> str:
        """Stable video id (same value stored in ``anchors.youtube_id`` / ``transcript.youtube_id``)."""
        return self.transcript_id or ""
