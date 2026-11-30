"""Per-video pipeline debug logs stored in Postgres (gzip-compressed payloads)."""

from __future__ import annotations

import gzip
import json
from typing import Any, Dict, Optional

from django.db import models

from app.django_environment import default_pipeline_environment


class PipelineDebugLog(models.Model):
    """One extract/article call payload, or the merged metrics document per video.

    ``kind=metrics`` rows are unique per ``(environment, youtube_id)`` (partial
    unique constraint) and mirror the old on-disk ``metrics.json``. Call-log
    rows (``extract`` / ``article``) are insert-only; their ``payload`` may be
    null after a size-cap skip. Retention moves or deletes old call-log rows
    via :class:`PipelineDebugLogArchive` / hard delete.

    ``environment`` separates rows when multiple stacks share one database
    (e.g. dev + staging → ``shared-django-db``).
    """

    environment = models.CharField(
        max_length=16,
        default=default_pipeline_environment,
        db_index=True,
    )
    youtube_id = models.TextField(db_index=True)
    kind = models.TextField(db_index=True)
    label = models.TextField(blank=True, default="")
    run_id = models.TextField(blank=True, default="", db_index=True)
    pipeline_run_id = models.TextField(blank=True, default="", db_index=True)
    article_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    status = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    metrics = models.JSONField(null=True, blank=True)
    payload = models.BinaryField(null=True, blank=True)
    payload_codec = models.TextField(default="gzip")
    payload_sha256 = models.CharField(max_length=64, blank=True, default="")
    payload_bytes = models.IntegerField(null=True, blank=True)
    payload_uncompressed_bytes = models.IntegerField(null=True, blank=True)
    payload_omitted_reason = models.TextField(blank=True, default="")

    class Meta:
        db_table = "pipeline_debug_log"
        ordering = ["-created_at", "-id"]
        verbose_name = "pipeline debug log"
        verbose_name_plural = "pipeline debug logs"
        indexes = [
            models.Index(fields=["youtube_id", "kind"], name="pdl_youtube_kind_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["environment", "youtube_id"],
                condition=models.Q(kind="metrics"),
                name="pipeline_debug_log_one_metrics_per_env_youtube",
            ),
            # Dedup identical call-log payloads per env+video+kind. Metrics rows
            # are excluded (they upsert and typically have an empty sha256).
            models.UniqueConstraint(
                fields=["environment", "youtube_id", "kind", "payload_sha256"],
                condition=(
                    models.Q(kind__in=["extract", "article"])
                    & ~models.Q(payload_sha256="")
                ),
                name="pipeline_debug_log_unique_env_call_payload_sha",
            ),
        ]

    def __str__(self) -> str:
        return f"[{self.environment}] {self.youtube_id} {self.kind} {self.label}"

    def decompress_payload(self) -> Optional[Dict[str, Any]]:
        """Return the decompressed JSON payload, or ``None`` if absent/unreadable."""
        if not self.payload:
            return None
        try:
            if self.payload_codec == "gzip":
                raw = gzip.decompress(bytes(self.payload))
            else:
                raw = bytes(self.payload)
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001
            return None


class PipelineDebugLogArchive(models.Model):
    """Cold copy of a former hot ``PipelineDebugLog`` call-log row.

    Retention ``--archive`` moves extract/article rows here (same DB, separate
    table) so the hot table and its BYTEA TOAST stay lean. Metrics rows are
    never archived by the retention command.
    """

    original_id = models.BigIntegerField(db_index=True)
    environment = models.CharField(
        max_length=16,
        default=default_pipeline_environment,
        db_index=True,
    )
    youtube_id = models.TextField(db_index=True)
    kind = models.TextField(db_index=True)
    label = models.TextField(blank=True, default="")
    run_id = models.TextField(blank=True, default="", db_index=True)
    pipeline_run_id = models.TextField(blank=True, default="", db_index=True)
    article_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    status = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(null=True, blank=True, db_index=True)
    archived_at = models.DateTimeField(auto_now_add=True, db_index=True)
    metrics = models.JSONField(null=True, blank=True)
    payload = models.BinaryField(null=True, blank=True)
    payload_codec = models.TextField(default="gzip")
    payload_sha256 = models.CharField(max_length=64, blank=True, default="")
    payload_bytes = models.IntegerField(null=True, blank=True)
    payload_uncompressed_bytes = models.IntegerField(null=True, blank=True)
    payload_omitted_reason = models.TextField(blank=True, default="")

    class Meta:
        db_table = "pipeline_debug_log_archive"
        ordering = ["-archived_at", "-id"]
        verbose_name = "pipeline debug log archive"
        verbose_name_plural = "pipeline debug log archives"

    def __str__(self) -> str:
        return (
            f"archive:{self.original_id} [{self.environment}] "
            f"{self.youtube_id} {self.kind}"
        )
