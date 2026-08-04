from django.db import models
from django.utils.text import slugify

from api.models.reference import ArticleType, Journalist, Tone
from api.models.transcript import Transcript


def make_article_slug(title: str | None, article_id: int) -> str:
    base = slugify(title or "")[:80]
    if base:
        return f"{base}-{article_id}"
    return f"article-{article_id}"


class Article(models.Model):
    committee = models.TextField(blank=True, default="")
    youtube_id = models.TextField(blank=True, default="", db_index=True)
    journalist = models.ForeignKey(
        Journalist,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column="journalist_id",
        related_name="articles",
    )
    title = models.TextField(blank=True, default="")
    content = models.TextField(blank=True, default="")
    transcript = models.ForeignKey(
        Transcript,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column="transcript_id",
        related_name="articles",
    )
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    tone = models.ForeignKey(
        Tone,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column="tone_id",
        related_name="articles",
    )
    article_type = models.ForeignKey(
        ArticleType,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column="article_type_id",
        related_name="articles",
    )
    bullet_points = models.TextField(blank=True, default="")
    view_count = models.IntegerField(null=True, blank=True)
    spell_checked = models.BooleanField(default=False)
    slug = models.CharField(max_length=255, unique=True)

    class Meta:
        db_table = "articles"
        ordering = ["-published_at", "-id"]

    def __str__(self) -> str:
        return self.title or f"Article {self.pk}"

    def summary_for_api(self, max_len: int = 200) -> str:
        if self.bullet_points and self.bullet_points.strip():
            return self.bullet_points.strip()
        text = (self.content or "").strip()
        if len(text) <= max_len:
            return text
        return text[: max_len - 1].rstrip() + "…"

    def ensure_slug(self) -> None:
        expected = make_article_slug(self.title, self.pk)
        if self.slug != expected:
            self.slug = expected
