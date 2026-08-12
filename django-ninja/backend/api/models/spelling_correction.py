from django.db import models

from api.models.anchor import Anchor
from api.models.transcript import Transcript


class SpellingCorrection(models.Model):
    """Spell-check pass audit row — one spelling fix applied to an anchor or bullet."""

    transcript = models.ForeignKey(
        Transcript,
        to_field="youtube_id",
        db_column="youtube_id",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="spelling_corrections",
    )
    run_id = models.TextField(db_index=True)
    anchor = models.ForeignKey(
        Anchor,
        on_delete=models.CASCADE,
        db_column="anchor_id",
        related_name="spelling_corrections",
    )
    target_kind = models.TextField(default="factual_anchor")
    original_term = models.TextField()
    corrected_term = models.TextField()
    audit_note = models.TextField(blank=True, default="")
    extractor_name = models.TextField()
    model = models.TextField(blank=True, default="")
    created_at = models.DateTimeField()

    class Meta:
        db_table = "spelling_corrections"
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"SpellingCorrection {self.pk}: {self.original_term!r} → {self.corrected_term!r}"

    @property
    def youtube_id(self) -> str:
        return self.transcript_id or ""
