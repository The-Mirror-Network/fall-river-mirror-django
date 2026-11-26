from django.db import models

from api.models.article import Article
from api.models.transcript import Transcript


class Art(models.Model):
    """AI-generated artwork linked to an article and/or transcript."""

    artist_name = models.TextField(blank=True, default="")
    title = models.TextField(blank=True, default="")
    prompt = models.TextField(blank=True, default="")
    medium = models.TextField(blank=True, default="")
    aesthetic = models.TextField(blank=True, default="")
    image_url = models.TextField(blank=True, default="")
    image_data = models.BinaryField(null=True, blank=True)
    snippet = models.TextField(blank=True, default="")
    model = models.TextField(blank=True, default="")
    transcript = models.ForeignKey(
        Transcript,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column="transcript_id",
        related_name="artworks",
    )
    article = models.ForeignKey(
        Article,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column="article_id",
        related_name="artworks",
    )
    created_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "art"
        ordering = ["-id"]
        verbose_name = "artwork"
        verbose_name_plural = "artwork"

    def __str__(self) -> str:
        return self.title or f"Art {self.pk}"
