"""Staff-only read API for Postgres pipeline debug logs (metadata + download)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Optional

from django.http import HttpResponse
from ninja import Router, Schema
from ninja.errors import HttpError

from api.models import PipelineDebugLog
from app.agent_kit.utility_classes.run_logging import decompress_payload_bytes
from app.django_environment import get_django_environment

router = Router(tags=["pipeline-debug-logs"])


class PipelineDebugLogMetaOut(Schema):
    """Metadata only — never includes the compressed payload blob."""

    id: int
    environment: str
    youtube_id: str
    kind: str
    label: str
    run_id: str
    pipeline_run_id: str
    article_id: Optional[int] = None
    status: str
    started_at: Optional[str] = None
    created_at: str
    metrics: Optional[dict[str, Any]] = None
    payload_codec: str
    payload_sha256: str
    payload_bytes: Optional[int] = None
    payload_uncompressed_bytes: Optional[int] = None
    payload_omitted_reason: str
    has_payload: bool


class PipelineDebugLogPageOut(Schema):
    items: list[PipelineDebugLogMetaOut]
    page: int
    page_size: int
    total: int
    total_pages: int


def _require_staff(request) -> None:
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        raise HttpError(401, "Authentication required")
    if not user.is_staff:
        raise HttpError(403, "Staff only")


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    return value.isoformat()


def _serialize_meta(row: PipelineDebugLog, *, include_metrics: bool) -> PipelineDebugLogMetaOut:
    # payload is deferred on list/detail — use payload_bytes only.
    has_payload = int(row.payload_bytes or 0) > 0
    return PipelineDebugLogMetaOut(
        id=row.pk,
        environment=row.environment or "",
        youtube_id=row.youtube_id,
        kind=row.kind,
        label=row.label or "",
        run_id=row.run_id or "",
        pipeline_run_id=row.pipeline_run_id or "",
        article_id=row.article_id,
        status=row.status or "",
        started_at=_iso(row.started_at),
        created_at=_iso(row.created_at) or "",
        metrics=(row.metrics if include_metrics else None),
        payload_codec=row.payload_codec or "gzip",
        payload_sha256=row.payload_sha256 or "",
        payload_bytes=row.payload_bytes,
        payload_uncompressed_bytes=row.payload_uncompressed_bytes,
        payload_omitted_reason=row.payload_omitted_reason or "",
        has_payload=has_payload,
    )


def _parse_dt(raw: Optional[str], *, label: str) -> Optional[datetime]:
    if raw is None or not str(raw).strip():
        return None
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise HttpError(422, f"Invalid {label}: {raw!r}") from exc


def _filtered_qs(
    *,
    environment: Optional[str],
    youtube_id: Optional[str],
    kind: Optional[str],
    pipeline_run_id: Optional[str],
    created_after: Optional[str],
    created_before: Optional[str],
):
    qs = PipelineDebugLog.objects.all().defer("payload")
    env = (environment or "").strip().lower() if environment is not None else ""
    if not env:
        env = get_django_environment()
    if env != "all":
        qs = qs.filter(environment=env)
    if youtube_id and youtube_id.strip():
        qs = qs.filter(youtube_id=youtube_id.strip())
    if kind and kind.strip():
        qs = qs.filter(kind=kind.strip())
    if pipeline_run_id and pipeline_run_id.strip():
        qs = qs.filter(pipeline_run_id=pipeline_run_id.strip())
    after = _parse_dt(created_after, label="created_after")
    before = _parse_dt(created_before, label="created_before")
    if after is not None:
        qs = qs.filter(created_at__gte=after)
    if before is not None:
        qs = qs.filter(created_at__lte=before)
    return qs.order_by("-created_at", "-id")


@router.get(
    "/pipeline-debug-logs",
    response=PipelineDebugLogPageOut,
)
def list_pipeline_debug_logs(
    request,
    environment: Optional[str] = None,
    youtube_id: Optional[str] = None,
    kind: Optional[str] = None,
    pipeline_run_id: Optional[str] = None,
    created_after: Optional[str] = None,
    created_before: Optional[str] = None,
    page: int = 1,
    page_size: int = 25,
):
    """Paginated metadata list. Never returns payload blobs.

    ``environment`` defaults to the current ``DJANGO_ENVIRONMENT``; pass
    ``all`` to include every environment.
    """
    _require_staff(request)
    qs = _filtered_qs(
        environment=environment,
        youtube_id=youtube_id,
        kind=kind,
        pipeline_run_id=pipeline_run_id,
        created_after=created_after,
        created_before=created_before,
    )
    size = max(1, min(int(page_size or 25), 100))
    total = qs.count()
    total_pages = max(1, (total + size - 1) // size) if total else 0
    current = page if page >= 1 else 1
    if total_pages and current > total_pages:
        current = total_pages
    offset = (current - 1) * size if total else 0
    rows = list(qs[offset : offset + size])
    return PipelineDebugLogPageOut(
        items=[_serialize_meta(row, include_metrics=True) for row in rows],
        page=current if total else 1,
        page_size=size,
        total=total,
        total_pages=total_pages,
    )


@router.get(
    "/pipeline-debug-logs/{log_id}",
    response=PipelineDebugLogMetaOut,
)
def get_pipeline_debug_log(request, log_id: int):
    """Single-row metadata (payload BYTEA deferred / omitted)."""
    _require_staff(request)
    row = (
        PipelineDebugLog.objects.defer("payload")
        .filter(pk=log_id)
        .first()
    )
    if row is None:
        raise HttpError(404, "Pipeline debug log not found")
    return _serialize_meta(row, include_metrics=True)


@router.get("/pipeline-debug-logs/{log_id}/download")
def download_pipeline_debug_log(request, log_id: int):
    """Return decompressed JSON payload (or metrics document for kind=metrics)."""
    _require_staff(request)
    try:
        row = PipelineDebugLog.objects.get(pk=log_id)
    except PipelineDebugLog.DoesNotExist as exc:
        raise HttpError(404, "Pipeline debug log not found") from exc

    if row.kind == "metrics":
        body = json.dumps(
            row.metrics if isinstance(row.metrics, dict) else {},
            ensure_ascii=False,
            indent=2,
            default=str,
        )
        filename = "metrics.json"
    else:
        if not row.payload:
            raise HttpError(
                404,
                f"No payload ({row.payload_omitted_reason or 'empty'})",
            )
        data = decompress_payload_bytes(
            bytes(row.payload), row.payload_codec or "gzip"
        )
        if data is None:
            raise HttpError(500, "Failed to decompress payload")
        body = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        filename = f"{row.youtube_id}_{row.kind}_{row.label or 'main'}.json"

    response = HttpResponse(body, content_type="application/json")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
