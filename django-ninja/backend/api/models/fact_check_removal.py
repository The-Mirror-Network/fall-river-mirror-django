from django.db import models

from api.models.anchor import Anchor
from api.models.transcript import Transcript


class FactCheckRemoval(models.Model):
    """Fact-check pass audit row (removed, corrected, added, unresolved, etc.)."""

    transcript = models.ForeignKey(
        Transcript,
        to_field="youtube_id",
        db_column="youtube_id",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="fact_check_removals",
    )
    run_id = models.TextField(db_index=True)
    kind = models.TextField(default="removed")
    anchor = models.ForeignKey(
        Anchor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column="anchor_id",
        related_name="fact_check_removals",
    )
    original_timestamp_string = models.TextField(blank=True, default="")
    original_anchor_headline = models.TextField(blank=True, default="")
    original_anchor_text = models.TextField(blank=True, default="")
    audit_note = models.TextField(blank=True, default="")
    extractor_name = models.TextField()
    model = models.TextField(blank=True, default="")
    created_at = models.DateTimeField()

    class Meta:
        db_table = "fact_check_removals"
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"FactCheckRemoval {self.pk}: {self.kind}"

    @property
    def youtube_id(self) -> str:
        return self.transcript_id or ""
