import math
import re

from django.db import models
from django.utils.text import slugify

from pgvector.django import HnswIndex, VectorField

from api.models.category import Category, category_name, get_uncategorized, get_uncategorized_id
from api.models.reference import ArticleType, Journalist, Tone
from api.models.transcript import Transcript
from api.rag_constants import EMBEDDING_DIMENSIONS

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
# Standard newspaper / NYT-style reading pace.
_WORDS_PER_MINUTE = 200


def make_article_slug(title: str, article_id: int | None = None) -> str:
    base = slugify(title or "")[:80] or "article"
    return f"{base}"


class Article(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.SET(get_uncategorized),
        default=get_uncategorized_id,
        db_column="category_id",
        related_name="articles",
    )
    youtube = models.ForeignKey(
        Transcript,
        to_field="youtube_id",
        db_column="youtube_id",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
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
        on_delete=models.PROTECT,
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
    comic_meta = models.JSONField(blank=True, null=True)
    embedded_at = models.DateTimeField(null=True, blank=True)
    embedding_model = models.TextField(blank=True, default="")
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS, null=True, blank=True)

    class Meta:
        db_table = "articles"
        ordering = ["-published_at", "-id"]
        indexes = [
            HnswIndex(
                name="articles_embedding_hnsw",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]

    def __str__(self) -> str:
        return self.title or f"Article {self.pk}"

    def save(self, *args, **kwargs):
        if self.transcript_id:
            tr = self.transcript
            if tr and tr.youtube_id:
                self.youtube_id = tr.youtube_id
        elif not self.youtube_id:
            self.youtube_id = None
        super().save(*args, **kwargs)

    def text_to_embed(self) -> str:
        """One plain-text blob per article: title, bullets, body."""
        title = (self.title or "").strip()
        bullets = _WS_RE.sub(" ", _TAG_RE.sub(" ", self.bullet_points or "")).strip()
        body = _WS_RE.sub(" ", _TAG_RE.sub(" ", self.content or "")).strip()
        return "\n\n".join(part for part in (title, bullets, body) if part)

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

    def primary_artwork(self):
        """Latest artwork with stored image bytes or an external URL."""
        prefetched = getattr(self, "prefetched_artworks", None)
        if prefetched is not None:
            return prefetched[0] if prefetched else None

        from django.db.models import Q

        from api.models.art import Art

        return (
            Art.objects.filter(article_id=self.pk)
            .filter(Q(image_data__isnull=False) | ~Q(image_url=""))
            .only("id", "image_url", "article_id")
            .order_by("-id")
            .first()
        )

    def image_url_for_api(self) -> str:
        art = self.primary_artwork()
        if not art:
            return ""
        if art.image_url:
            return art.image_url
        # Cache-busting version parameter from updated_at timestamp
        version = int(art.updated_at.timestamp()) if hasattr(art, "updated_at") and art.updated_at else art.pk
        return f"/api/image/{art.pk}?v={version}"

    def section_label(self) -> str:
        if self.article_type_id and self.article_type:
            return self.article_type.name.replace("_", " ").title()
        if self.category_id:
            return category_name(self)
        return "Fall River"

    def read_minutes(self) -> int:
        """Minutes to read the full article body (same value for list + detail)."""
        text = f"{self.content or ''} {self.bullet_points or ''}"
        plain = _WS_RE.sub(" ", _TAG_RE.sub(" ", text)).strip()
        words = len(plain.split()) if plain else 0
        if words == 0:
            return 1
        return max(1, min(60, math.ceil(words / _WORDS_PER_MINUTE)))
