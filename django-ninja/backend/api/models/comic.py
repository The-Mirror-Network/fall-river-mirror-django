"""Comic series and in-flight run models (HITL draft → publish)."""

from __future__ import annotations

from django.conf import settings
from django.db import models


class ComicSeries(models.Model):
    slug = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=128)
    creator_name = models.CharField(max_length=128, blank=True, default="")
    artist_name = models.CharField(max_length=128, blank=True, default="")
    panel_count = models.PositiveSmallIntegerField(default=4)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "comic_series"
        ordering = ["name"]
        verbose_name = "comic series"
        verbose_name_plural = "comic series"

    def __str__(self) -> str:
        return self.name


class ComicRun(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        IN_REVIEW = "in_review", "In review"
        APPROVED = "approved", "Approved"
        PUBLISHED = "published", "Published"
        REJECTED = "rejected", "Rejected"

    class Source(models.TextChoices):
        ANCHORS = "anchors", "Anchors"
        ARTICLE = "article", "Article"

    series = models.ForeignKey(
        ComicSeries,
        on_delete=models.CASCADE,
        related_name="runs",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    source = models.CharField(
        max_length=16,
        choices=Source.choices,
        default=Source.ANCHORS,
    )
    source_meta = models.JSONField(blank=True, default=dict)
    storyline = models.JSONField(blank=True, null=True)
    script = models.JSONField(blank=True, null=True)
    revision = models.PositiveIntegerField(default=0)
    feedback_log = models.JSONField(blank=True, default=list)
    preview_token_hash = models.CharField(max_length=64, blank=True, default="")
    preview_token_issued_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True, default="")
    article = models.ForeignKey(
        "api.Article",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="comic_runs",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_comic_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "comic_runs"
        ordering = ["-created_at"]
        verbose_name = "comic run"
        verbose_name_plural = "comic runs"

    def __str__(self) -> str:
        title = ""
        if isinstance(self.script, dict):
            title = str(self.script.get("title") or "").strip()
        return f"{self.series.slug} run {self.pk}" + (f" — {title}" if title else "")

    @property
    def title(self) -> str:
        if isinstance(self.script, dict):
            return str(self.script.get("title") or "").strip()
        return ""


class ComicRunPanel(models.Model):
    run = models.ForeignKey(
        ComicRun,
        on_delete=models.CASCADE,
        related_name="panels",
    )
    panel_index = models.PositiveSmallIntegerField()
    revision = models.PositiveIntegerField(default=0)
    art = models.ForeignKey(
        "api.Art",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="comic_run_panels",
    )
    is_selected = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "comic_run_panels"
        ordering = ["run_id", "panel_index", "-revision"]
        verbose_name = "comic run panel"
        verbose_name_plural = "comic run panels"
        indexes = [
            models.Index(
                fields=["run", "panel_index", "is_selected"],
                name="comic_run_p_run_id_7f8a2c_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"Run {self.run_id} panel {self.panel_index} r{self.revision}"
