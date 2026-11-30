"""Per-video run logging + timing/token metrics.

Centralizes where extractor passes and journalist steps drop their debug
logs and their timing/token metrics. Backend is selected by
``PIPELINE_LOG_BACKEND``::

    off       — no-op writers (report success; pipeline continues)
    files     — ``logs/<youtube_id>/`` on disk (default; current behavior)
    postgres  — compressed rows in ``pipeline_debug_log``

File layout when ``files`` is active::

    logs/<youtube_id>/
      <ts>_extract_<pass>_r<run_id>.json   # full extraction call payloads
      <ts>_article_<step>.json             # full article-creation payloads
      metrics.json                         # merged timing + token breakdown

``metrics.json`` / the ``kind=metrics`` row accumulates across pipeline stages
(extraction runs at one point, article writing later) and across reruns. A
fresh extraction ``run_id`` replaces the prior extraction section; re-writing
an article replaces the matching article step entry.

Every write here is best-effort: a logging failure is logged at WARNING and
swallowed, because observability must never break the pipeline.

Invalid ``PIPELINE_LOG_BACKEND`` values fall back to ``files`` with a WARNING
(prefer keeping production behavior over failing startup for a typo).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Tuple

logger = logging.getLogger(__name__)

LOG_ROOT = Path("logs")

# Normalized token fields used everywhere downstream.
_TOKEN_FIELDS = ("prompt", "cached", "output", "total")

_VALID_BACKENDS = frozenset({"off", "files", "postgres"})
_DEFAULT_PAYLOAD_MAX_BYTES = 8 * 1024 * 1024  # 8 MiB compressed

# Optional correlation ids for the current pipeline HTTP run / article / video.
_ctx_pipeline_run_id: ContextVar[Optional[str]] = ContextVar(
    "pipeline_log_pipeline_run_id", default=None
)
_ctx_article_id: ContextVar[Optional[int]] = ContextVar(
    "pipeline_log_article_id", default=None
)
_ctx_youtube_id: ContextVar[Optional[str]] = ContextVar(
    "pipeline_log_youtube_id", default=None
)


class EnvironmentLogPrefixFilter(logging.Filter):
    """Prepend ``[<env>]`` / ``[yt=…]`` to pipeline logger messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        from app.django_environment import get_django_environment, pipeline_log_prefix

        env = get_django_environment()
        msg = record.msg
        if isinstance(msg, str) and msg.startswith(f"[{env}]"):
            return True
        if isinstance(msg, str):
            record.msg = (
                f"{pipeline_log_prefix(youtube_id=get_context_youtube_id())} {msg}"
            )
        return True


logger.addFilter(EnvironmentLogPrefixFilter())


@contextmanager
def pipeline_log_context(
    *,
    pipeline_run_id: Optional[str] = None,
    article_id: Optional[int] = None,
    youtube_id: Optional[str] = None,
) -> Iterator[None]:
    """Bind optional correlation ids for writers in this context."""
    tokens = []
    if pipeline_run_id is not None:
        tokens.append(_ctx_pipeline_run_id.set(str(pipeline_run_id)))
    if article_id is not None:
        tokens.append(_ctx_article_id.set(int(article_id)))
    if youtube_id is not None:
        tokens.append(_ctx_youtube_id.set(_safe(str(youtube_id), "unknown")))
    try:
        yield
    finally:
        for token in reversed(tokens):
            token.var.reset(token)


def get_context_youtube_id() -> Optional[str]:
    """Return the youtube_id bound in :func:`pipeline_log_context`, if any."""
    return _ctx_youtube_id.get()


def _resolve_pipeline_run_id(explicit: Optional[str]) -> str:
    if explicit is not None and str(explicit).strip():
        return str(explicit).strip()
    current = _ctx_pipeline_run_id.get()
    return str(current).strip() if current else ""


def _resolve_article_id(explicit: Optional[int]) -> Optional[int]:
    if explicit is not None:
        return int(explicit)
    return _ctx_article_id.get()


def _safe(component: Optional[str], fallback: str = "unknown") -> str:
    """Make a path/filename component filesystem-safe (no separators)."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (component or "").strip())
    return cleaned or fallback


def video_log_dir(youtube_id: Optional[str]) -> Path:
    """Return (and create) ``logs/<youtube_id>/`` for this video."""
    path = LOG_ROOT / _safe(youtube_id, "unknown")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_log_backend() -> str:
    """Return the active pipeline log backend (``off`` / ``files`` / ``postgres``).

    Invalid values fall back to ``files`` and log a WARNING. Read from the
    environment on every call so tests can monkeypatch mid-run.
    """
    raw = (os.environ.get("PIPELINE_LOG_BACKEND") or "files").strip().lower()
    if raw in _VALID_BACKENDS:
        return raw
    logger.warning(
        "Invalid PIPELINE_LOG_BACKEND=%r; falling back to 'files'",
        raw,
    )
    return "files"


def get_payload_max_bytes() -> int:
    """Compressed payload size cap (bytes). Default 8 MiB."""
    raw = os.environ.get("PIPELINE_LOG_PAYLOAD_MAX_BYTES")
    if raw is None or raw.strip() == "":
        return _DEFAULT_PAYLOAD_MAX_BYTES
    try:
        return int(raw)
    except ValueError:
        logger.warning(
            "Invalid PIPELINE_LOG_PAYLOAD_MAX_BYTES=%r; using %s",
            raw,
            _DEFAULT_PAYLOAD_MAX_BYTES,
        )
        return _DEFAULT_PAYLOAD_MAX_BYTES


# ---------------------------------------------------------------------------
# Token-usage normalization
# ---------------------------------------------------------------------------


def empty_usage() -> Dict[str, int]:
    """A zeroed token-usage dict with the canonical fields."""
    return {field: 0 for field in _TOKEN_FIELDS}


def add_usage(
    a: Optional[Dict[str, Any]], b: Optional[Dict[str, Any]]
) -> Dict[str, int]:
    """Field-wise sum of two usage dicts (missing fields treated as 0)."""
    a = a or {}
    b = b or {}
    return {
        field: int(a.get(field, 0) or 0) + int(b.get(field, 0) or 0)
        for field in _TOKEN_FIELDS
    }


def normalize_gemini_usage(response: Any) -> Optional[Dict[str, int]]:
    """Pull ``usage_metadata`` off a google-genai response into our shape.

    ``cached`` is the slice of prompt tokens served from cached content
    (cheaper, and the bulk of each cached extraction pass). Returns ``None``
    when the response carries no usage metadata.
    """
    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return None
    prompt = getattr(meta, "prompt_token_count", None) or 0
    cached = getattr(meta, "cached_content_token_count", None) or 0
    output = getattr(meta, "candidates_token_count", None) or 0
    total = getattr(meta, "total_token_count", None) or 0
    return {
        "prompt": int(prompt),
        "cached": int(cached),
        "output": int(output),
        "total": int(total),
    }


def normalize_xai_usage(response: Any) -> Optional[Dict[str, int]]:
    """Pull token usage off an xAI ``chat.sample()`` response.

    The xAI SDK shape is less stable than google-genai's, so fields are read
    defensively, tolerating OpenAI-compatible aliases. Returns ``None`` when
    no usage object is present.
    """
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    prompt = (
        getattr(usage, "prompt_tokens", None)
        or getattr(usage, "input_tokens", None)
        or 0
    )
    output = (
        getattr(usage, "completion_tokens", None)
        or getattr(usage, "output_tokens", None)
        or 0
    )
    total = getattr(usage, "total_tokens", None) or 0
    cached = 0
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        cached = getattr(details, "cached_tokens", None) or 0
    if not total:
        total = int(prompt) + int(output)
    return {
        "prompt": int(prompt),
        "cached": int(cached),
        "output": int(output),
        "total": int(total),
    }


def normalize_anthropic_usage(message: Any) -> Optional[Dict[str, int]]:
    """Pull token usage off an Anthropic ``messages.create`` response."""
    usage = getattr(message, "usage", None)
    if usage is None:
        return None
    prompt = getattr(usage, "input_tokens", None) or 0
    output = getattr(usage, "output_tokens", None) or 0
    cached = getattr(usage, "cache_read_input_tokens", None) or 0
    return {
        "prompt": int(prompt),
        "cached": int(cached),
        "output": int(output),
        "total": int(prompt) + int(output),
    }


# ---------------------------------------------------------------------------
# Compression helpers
# ---------------------------------------------------------------------------


def compress_payload(payload: Dict[str, Any]) -> Tuple[bytes, str, int, int]:
    """Gzip-compress a JSON payload.

    Returns ``(compressed_bytes, sha256_hex, uncompressed_len, compressed_len)``.
    SHA-256 is of the uncompressed UTF-8 JSON.
    """
    utf8 = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    digest = hashlib.sha256(utf8).hexdigest()
    compressed = gzip.compress(utf8, compresslevel=6)
    return compressed, digest, len(utf8), len(compressed)


def decompress_payload_bytes(
    blob: bytes, codec: str = "gzip"
) -> Optional[Dict[str, Any]]:
    """Decompress a stored payload blob back to a dict."""
    try:
        if codec == "gzip":
            raw = gzip.decompress(blob)
        else:
            raw = blob
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _call_log_metrics_subset(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Small timing/token summary kept on call-log rows after payload prune."""
    subset: Dict[str, Any] = {}
    if "elapsed_seconds" in payload:
        subset["elapsed_seconds"] = payload["elapsed_seconds"]
    tokens = payload.get("tokens")
    if tokens is None:
        tokens = payload.get("token_usage")
    if tokens is not None:
        subset["tokens"] = tokens
    if payload.get("model") is not None:
        subset["model"] = payload["model"]
    return subset


def _parse_started_at(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    except Exception:  # noqa: BLE001
        return None


def _ensure_django_ready() -> bool:
    """Ensure Django apps are ready; return False if setup fails."""
    try:
        from django.apps import apps

        if apps.ready:
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        from app.data.django_bootstrap import ensure_django

        ensure_django()
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("pipeline log: ensure_django failed: %s", e)
        return False


# ---------------------------------------------------------------------------
# File + metric writers
# ---------------------------------------------------------------------------


def write_call_log(
    youtube_id: Optional[str],
    kind: str,
    label: str,
    started_at: Optional[str],
    payload: Dict[str, Any],
    *,
    pipeline_run_id: Optional[str] = None,
    article_id: Optional[int] = None,
) -> Optional[str]:
    """Write a full per-call debug payload via the configured backend.

    Filename (files backend): ``<safe_started_at>_<kind>_<label>.json``.

    Returns a location token on success (filesystem path, ``db:…``, or
    ``off``), or ``None`` if every attempted write failed.
    """
    backend = get_log_backend()
    if backend == "off":
        return "off"

    resolved_run = _resolve_pipeline_run_id(pipeline_run_id)
    resolved_article = _resolve_article_id(article_id)

    results: list[str] = []
    if backend == "files":
        path = _write_call_log_file(youtube_id, kind, label, started_at, payload)
        if path is not None:
            results.append(str(path))
    elif backend == "postgres":
        token = _write_call_log_postgres(
            youtube_id,
            kind,
            label,
            started_at,
            payload,
            pipeline_run_id=resolved_run,
            article_id=resolved_article,
        )
        if token is not None:
            results.append(token)
    return results[0] if results else None


def _write_call_log_file(
    youtube_id: Optional[str],
    kind: str,
    label: str,
    started_at: Optional[str],
    payload: Dict[str, Any],
) -> Optional[Path]:
    try:
        directory = video_log_dir(youtube_id)
        ts = started_at or datetime.now(timezone.utc).isoformat()
        safe_ts = ts.replace(":", "-")
        filename = f"{safe_ts}_{_safe(kind, 'call')}_{_safe(label, 'main')}.json"
        path = directory / filename
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
        return path
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "write_call_log failed yt=%s kind=%s label=%s: %s",
            youtube_id,
            kind,
            label,
            e,
        )
        return None


def _write_call_log_postgres(
    youtube_id: Optional[str],
    kind: str,
    label: str,
    started_at: Optional[str],
    payload: Dict[str, Any],
    *,
    pipeline_run_id: str = "",
    article_id: Optional[int] = None,
) -> Optional[str]:
    yt_token = None
    try:
        if not _ensure_django_ready():
            return None
        from django.db import IntegrityError, transaction

        from api.models import PipelineDebugLog
        from app.django_environment import get_django_environment

        safe_yt = _safe(youtube_id, "unknown")
        safe_kind = _safe(kind, "call")
        environment = get_django_environment()
        yt_token = _ctx_youtube_id.set(safe_yt)
        compressed, digest, uncompressed_len, compressed_len = compress_payload(
            payload
        )
        max_bytes = get_payload_max_bytes()
        omit_reason = ""
        stored_payload: Optional[bytes] = compressed
        stored_bytes = compressed_len
        if compressed_len > max_bytes:
            logger.warning(
                "pipeline log payload too large yt=%s kind=%s label=%s "
                "compressed=%s max=%s; omitting payload",
                youtube_id,
                kind,
                label,
                compressed_len,
                max_bytes,
            )
            omit_reason = "too_large"
            stored_payload = None
            stored_bytes = 0

        run_id = str(payload.get("run_id") or "")
        status = str(payload.get("parse_status") or "")
        metrics_subset = _call_log_metrics_subset(payload) or None

        fields = dict(
            environment=environment,
            youtube_id=safe_yt,
            kind=safe_kind,
            label=_safe(label, "main"),
            run_id=run_id,
            pipeline_run_id=pipeline_run_id or "",
            article_id=article_id,
            status=status,
            started_at=_parse_started_at(started_at),
            metrics=metrics_subset,
            payload=stored_payload,
            payload_codec="gzip",
            payload_sha256=digest,
            payload_bytes=stored_bytes,
            payload_uncompressed_bytes=uncompressed_len,
            payload_omitted_reason=omit_reason,
        )

        try:
            with transaction.atomic():
                row = PipelineDebugLog.objects.create(**fields)
        except IntegrityError:
            # Idempotent on (environment, youtube_id, kind, payload_sha256).
            existing = (
                PipelineDebugLog.objects.filter(
                    environment=environment,
                    youtube_id=safe_yt,
                    kind=safe_kind,
                    payload_sha256=digest,
                )
                .order_by("id")
                .first()
            )
            if existing is None:
                raise
            logger.info(
                "pipeline log duplicate payload skipped yt=%s kind=%s sha=%s id=%s",
                safe_yt,
                safe_kind,
                digest[:12],
                existing.pk,
            )
            return f"db:pipeline_debug_log:{existing.pk}"
        return f"db:pipeline_debug_log:{row.pk}"
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "write_call_log (postgres) failed yt=%s kind=%s label=%s: %s",
            youtube_id,
            kind,
            label,
            e,
        )
        return None
    finally:
        if yt_token is not None:
            _ctx_youtube_id.reset(yt_token)


def format_duration(seconds: Optional[float]) -> str:
    """Render a duration as ``MM:SS`` (or ``HH:MM:SS`` once it reaches an hour)."""
    total = int(round(float(seconds or 0)))
    if total < 0:
        total = 0
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


# Canonical ordering used when rendering the stages map so metrics.json reads
# top-to-bottom in pipeline order regardless of which stage wrote last.
_STAGE_ORDER = (
    "transcript_fetch",
    "extraction",
    "article_writing",
    "bullet_points",
    "image_generation",
)


def _load_metrics(path: Path) -> Dict[str, Any]:
    data: Dict[str, Any] = {}
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
        except Exception:  # noqa: BLE001
            data = {}
    if not isinstance(data, dict):
        data = {}
    return data


def _ordered_stages(stages: Dict[str, Any]) -> Dict[str, Any]:
    ordered: Dict[str, Any] = {}
    for key in _STAGE_ORDER:
        if key in stages:
            ordered[key] = stages[key]
    for key, value in stages.items():
        if key not in ordered:
            ordered[key] = value
    return ordered


def _recompute_totals(data: Dict[str, Any]) -> None:
    """Recompute ``totals`` from every stage's elapsed time and tokens."""
    stages = data.get("stages") or {}
    total_elapsed = 0.0
    total_tokens = empty_usage()
    for stage in stages.values():
        if not isinstance(stage, dict):
            continue
        total_elapsed += float(stage.get("elapsed_seconds") or 0)
        total_tokens = add_usage(total_tokens, stage.get("tokens"))
    data["totals"] = {
        "duration": format_duration(total_elapsed),
        "elapsed_seconds": round(total_elapsed, 3),
        "tokens": total_tokens,
    }


def _apply_metrics_mutate(
    youtube_id: Optional[str],
    data: Dict[str, Any],
    mutate,
) -> Dict[str, Any]:
    """Shared mutate / order / totals / updated_at path for file and postgres."""
    data.setdefault("youtube_id", _safe(youtube_id, "unknown"))
    if not isinstance(data.get("stages"), dict):
        data["stages"] = {}
    mutate(data)
    data["stages"] = _ordered_stages(data["stages"])
    _recompute_totals(data)
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    return data


def _write_metrics_file(
    youtube_id: Optional[str], mutate
) -> Optional[Path]:
    """Read-modify-write ``logs/<youtube_id>/metrics.json`` under ``mutate``."""
    try:
        directory = video_log_dir(youtube_id)
        path = directory / "metrics.json"
        data = _load_metrics(path)
        _apply_metrics_mutate(youtube_id, data, mutate)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        return path
    except Exception as e:  # noqa: BLE001
        logger.warning("metrics write failed yt=%s: %s", youtube_id, e)
        return None


def _locked_metrics_qs(qs):
    """Prefer ``select_for_update``; fall back if the backend rejects it."""
    try:
        return qs.select_for_update()
    except Exception:  # noqa: BLE001
        return qs


def _write_metrics_postgres(
    youtube_id: Optional[str],
    mutate,
    *,
    pipeline_run_id: str = "",
    article_id: Optional[int] = None,
) -> Optional[str]:
    """Upsert the single ``kind=metrics`` row for this env + youtube_id."""
    yt_token = None
    try:
        if not _ensure_django_ready():
            return None
        from django.db import IntegrityError, transaction

        from api.models import PipelineDebugLog
        from app.django_environment import get_django_environment

        safe_yt = _safe(youtube_id, "unknown")
        environment = get_django_environment()
        yt_token = _ctx_youtube_id.set(safe_yt)

        with transaction.atomic():
            base = PipelineDebugLog.objects.filter(
                environment=environment, youtube_id=safe_yt, kind="metrics"
            )
            row = _locked_metrics_qs(base).first()
            if row is None:
                # Race-safe create: unique constraint may reject a concurrent insert.
                try:
                    row = PipelineDebugLog.objects.create(
                        environment=environment,
                        youtube_id=safe_yt,
                        kind="metrics",
                        label="metrics",
                        pipeline_run_id=pipeline_run_id or "",
                        article_id=article_id,
                        metrics={},
                        payload=None,
                        payload_bytes=0,
                        payload_codec="gzip",
                        payload_sha256="",
                    )
                    row = _locked_metrics_qs(
                        PipelineDebugLog.objects.filter(pk=row.pk)
                    ).get()
                except IntegrityError:
                    row = _locked_metrics_qs(base).get()

            data = row.metrics if isinstance(row.metrics, dict) else {}
            data = dict(data)  # avoid mutating a shared reference
            _apply_metrics_mutate(youtube_id, data, mutate)
            row.metrics = data
            row.label = "metrics"
            row.payload = None
            row.payload_bytes = 0
            row.payload_omitted_reason = ""
            row.payload_sha256 = ""
            update_fields = [
                "metrics",
                "label",
                "payload",
                "payload_bytes",
                "payload_omitted_reason",
                "payload_sha256",
            ]
            if pipeline_run_id and not row.pipeline_run_id:
                row.pipeline_run_id = pipeline_run_id
                update_fields.append("pipeline_run_id")
            if article_id is not None:
                row.article_id = article_id
                update_fields.append("article_id")
            row.save(update_fields=update_fields)
        return f"db:pipeline_debug_log:{row.pk}"
    except Exception as e:  # noqa: BLE001
        logger.warning("metrics write (postgres) failed yt=%s: %s", youtube_id, e)
        return None
    finally:
        if yt_token is not None:
            _ctx_youtube_id.reset(yt_token)


def _write_metrics(
    youtube_id: Optional[str],
    mutate,
    *,
    pipeline_run_id: Optional[str] = None,
    article_id: Optional[int] = None,
) -> Optional[str]:
    """Apply ``mutate`` to the merged metrics document via the active backend."""
    backend = get_log_backend()
    if backend == "off":
        return "off"

    resolved_run = _resolve_pipeline_run_id(pipeline_run_id)
    resolved_article = _resolve_article_id(article_id)

    results: list[str] = []
    if backend == "files":
        path = _write_metrics_file(youtube_id, mutate)
        if path is not None:
            results.append(str(path))
    elif backend == "postgres":
        token = _write_metrics_postgres(
            youtube_id,
            mutate,
            pipeline_run_id=resolved_run,
            article_id=resolved_article,
        )
        if token is not None:
            results.append(token)
    return results[0] if results else None


def record_stage(
    youtube_id: Optional[str],
    stage_key: str,
    label: str,
    elapsed_seconds: float,
    *,
    model: Optional[str] = None,
    tokens: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
    pipeline_run_id: Optional[str] = None,
    article_id: Optional[int] = None,
) -> Optional[str]:
    """Create or replace a single-shot pipeline stage in metrics.

    Used for stages that are one timed unit per video (transcript fetch,
    article body, bullet points, image generation). Re-running
    a stage replaces its prior entry.
    """
    def mutate(data: Dict[str, Any]) -> None:
        stage: Dict[str, Any] = {
            "label": label,
            "duration": format_duration(elapsed_seconds),
            "elapsed_seconds": round(float(elapsed_seconds or 0), 3),
        }
        if model is not None:
            stage["model"] = model
        if tokens is not None:
            stage["tokens"] = tokens
        if extra:
            stage.update(extra)
        data["stages"][stage_key] = stage

    return _write_metrics(
        youtube_id,
        mutate,
        pipeline_run_id=pipeline_run_id,
        article_id=article_id,
    )


def record_extraction_pass(
    youtube_id: Optional[str],
    pass_entry: Dict[str, Any],
    *,
    run_id: str,
    model: Optional[str] = None,
    label: str = "Anchor extraction (Gemma Nye, 4-pass)",
    pipeline_run_id: Optional[str] = None,
    article_id: Optional[int] = None,
) -> Optional[str]:
    """Append one extractor pass into the ``extraction`` stage.

    Passes accumulate under ``stages.extraction.passes`` and the stage's token
    totals are recomputed from them. A new ``run_id`` clears prior passes so a
    re-extraction replaces rather than appends. The stage-level
    ``elapsed_seconds``/``duration`` (full wall time) is owned by
    :func:`set_stage_duration` and is not overwritten here.
    """
    def mutate(data: Dict[str, Any]) -> None:
        stage = data["stages"].get("extraction")
        if not isinstance(stage, dict):
            stage = {}
        # A new run replaces the previous run's passes.
        if stage.get("run_id") and stage.get("run_id") != run_id:
            stage = {}
        stage["label"] = label
        stage["run_id"] = run_id
        if model is not None:
            stage["model"] = model

        passes = stage.get("passes")
        if not isinstance(passes, list):
            passes = []
        pass_name = pass_entry.get("pass")
        passes = [p for p in passes if p.get("pass") != pass_name]
        passes.append(pass_entry)
        stage["passes"] = passes

        stage_tokens = empty_usage()
        for p in passes:
            stage_tokens = add_usage(stage_tokens, p.get("tokens"))
        stage["tokens"] = stage_tokens
        # Seed an elapsed from the passes until the stage timer sets the real
        # wall time; never shrink an already-set wall time.
        passes_elapsed = round(
            sum(float(p.get("elapsed_seconds") or 0) for p in passes), 3
        )
        if float(stage.get("elapsed_seconds") or 0) < passes_elapsed:
            stage["elapsed_seconds"] = passes_elapsed
            stage["duration"] = format_duration(passes_elapsed)

        data["stages"]["extraction"] = stage

    return _write_metrics(
        youtube_id,
        mutate,
        pipeline_run_id=pipeline_run_id,
        article_id=article_id,
    )


def set_stage_duration(
    youtube_id: Optional[str],
    stage_key: str,
    label: str,
    elapsed_seconds: float,
    *,
    pipeline_run_id: Optional[str] = None,
    article_id: Optional[int] = None,
) -> Optional[str]:
    """Set/override a stage's wall-clock duration without touching its detail.

    Used for the extraction stage so its ``elapsed_seconds`` reflects the full
    four-pass run (including Gemini cache create/delete overhead), while the
    nested per-pass timings stay intact.
    """
    def mutate(data: Dict[str, Any]) -> None:
        stage = data["stages"].get(stage_key)
        if not isinstance(stage, dict):
            stage = {}
        stage["label"] = label
        stage["elapsed_seconds"] = round(float(elapsed_seconds or 0), 3)
        stage["duration"] = format_duration(elapsed_seconds)
        data["stages"][stage_key] = stage

    return _write_metrics(
        youtube_id,
        mutate,
        pipeline_run_id=pipeline_run_id,
        article_id=article_id,
    )
