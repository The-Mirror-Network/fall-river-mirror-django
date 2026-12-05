"""Import historical on-disk pipeline debug logs into ``pipeline_debug_log``.

Scans ``logs/<youtube_id>/`` (or a configurable root) for
``*_extract_*.json``, ``*_article_*.json``, and ``metrics.json``. Does not
delete source files. Idempotent via the call-log unique constraint on
``(youtube_id, kind, payload_sha256)`` and the one-metrics-per-youtube
partial unique.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from api.models import PipelineDebugLog
from app.agent_kit.utility_classes import run_logging
from app.django_environment import get_django_environment

CALL_LOG_RE = re.compile(
    r"^(?P<ts>.+)_(?P<kind>extract|article)_(?P<label>.+)\.json$",
    re.IGNORECASE,
)


@dataclass
class ImportStats:
    imported: int = 0
    skipped: int = 0
    errors: int = 0
    omitted_payload: int = 0
    details: list[str] = field(default_factory=list)


def _default_log_root() -> Path:
    env = (os.environ.get("LOG_ROOT") or "").strip()
    if env:
        return Path(env)
    return Path(run_logging.LOG_ROOT)


def _restore_safe_ts(safe_ts: str) -> Optional[str]:
    """Best-effort undo of ``ts.replace(':', '-')`` used by the file writer."""
    if "T" not in safe_ts:
        return safe_ts
    date, rest = safe_ts.split("T", 1)
    match = re.match(
        r"^(\d{2})-(\d{2})-(\d{2})(?P<tz>Z|[+-]\d{2}-\d{2})?$",
        rest,
        re.IGNORECASE,
    )
    if not match:
        return safe_ts
    time = f"{match.group(1)}:{match.group(2)}:{match.group(3)}"
    tz = match.group("tz") or ""
    if tz and tz.upper() != "Z":
        # +00-00 → +00:00
        tz = f"{tz[0]}{tz[1:3]}:{tz[4:6]}"
    return f"{date}T{time}{tz}"


def _load_json(path: Path) -> Dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object in {path}")
    return data


def _import_call_log(
    *,
    youtube_id: str,
    kind: str,
    label: str,
    path: Path,
    dry_run: bool,
    stats: ImportStats,
    environment: str,
) -> None:
    try:
        payload = _load_json(path)
    except Exception as exc:  # noqa: BLE001
        stats.errors += 1
        stats.details.append(f"error {path}: {exc}")
        return

    match = CALL_LOG_RE.match(path.name)
    started_raw = _restore_safe_ts(match.group("ts")) if match else None
    started_at = run_logging._parse_started_at(started_raw)

    compressed, digest, unc, comp = run_logging.compress_payload(payload)
    max_bytes = run_logging.get_payload_max_bytes()
    omit_reason = ""
    stored_payload: Optional[bytes] = compressed
    stored_bytes = comp
    if comp > max_bytes:
        omit_reason = "too_large"
        stored_payload = None
        stored_bytes = 0
        stats.omitted_payload += 1

    existing = (
        PipelineDebugLog.objects.filter(
            environment=environment,
            youtube_id=youtube_id,
            kind=kind,
            payload_sha256=digest,
        )
        .order_by("id")
        .first()
    )
    if existing is not None:
        stats.skipped += 1
        stats.details.append(f"skip duplicate {path} -> id={existing.pk}")
        return

    if dry_run:
        stats.imported += 1
        note = f" (payload omitted: {omit_reason})" if omit_reason else ""
        stats.details.append(f"would import {path}{note}")
        return

    fields = dict(
        environment=environment,
        youtube_id=youtube_id,
        kind=kind,
        label=run_logging._safe(label, "main"),
        run_id=str(payload.get("run_id") or ""),
        pipeline_run_id="",
        article_id=None,
        status=str(payload.get("parse_status") or ""),
        started_at=started_at,
        metrics=run_logging._call_log_metrics_subset(payload) or None,
        payload=stored_payload,
        payload_codec="gzip",
        payload_sha256=digest,
        payload_bytes=stored_bytes,
        payload_uncompressed_bytes=unc,
        payload_omitted_reason=omit_reason,
    )
    try:
        with transaction.atomic():
            row = PipelineDebugLog.objects.create(**fields)
    except IntegrityError:
        # Race / concurrent import — treat as skip.
        stats.skipped += 1
        stats.details.append(f"skip duplicate (integrity) {path}")
        return
    except Exception as exc:  # noqa: BLE001
        stats.errors += 1
        stats.details.append(f"error {path}: {exc}")
        return

    stats.imported += 1
    note = f" (payload omitted: {omit_reason})" if omit_reason else ""
    stats.details.append(f"imported {path} -> id={row.pk}{note}")


def _import_metrics(
    *,
    youtube_id: str,
    path: Path,
    dry_run: bool,
    stats: ImportStats,
    environment: str,
) -> None:
    try:
        data = _load_json(path)
    except Exception as exc:  # noqa: BLE001
        stats.errors += 1
        stats.details.append(f"error {path}: {exc}")
        return

    existing = PipelineDebugLog.objects.filter(
        environment=environment, youtube_id=youtube_id, kind="metrics"
    ).first()
    if existing is not None and existing.metrics == data:
        stats.skipped += 1
        stats.details.append(f"skip unchanged metrics {path} -> id={existing.pk}")
        return

    if dry_run:
        action = "update" if existing else "import"
        stats.imported += 1
        stats.details.append(f"would {action} metrics {path}")
        return

    try:
        with transaction.atomic():
            if existing is None:
                try:
                    row = PipelineDebugLog.objects.create(
                        environment=environment,
                        youtube_id=youtube_id,
                        kind="metrics",
                        label="metrics",
                        metrics=data,
                        payload=None,
                        payload_bytes=0,
                        payload_codec="gzip",
                        payload_sha256="",
                    )
                except IntegrityError:
                    row = PipelineDebugLog.objects.get(
                        environment=environment,
                        youtube_id=youtube_id,
                        kind="metrics",
                    )
                    if row.metrics == data:
                        stats.skipped += 1
                        stats.details.append(
                            f"skip unchanged metrics {path} -> id={row.pk}"
                        )
                        return
                    row.metrics = data
                    row.save(update_fields=["metrics"])
            else:
                existing.metrics = data
                existing.save(update_fields=["metrics"])
                row = existing
    except Exception as exc:  # noqa: BLE001
        stats.errors += 1
        stats.details.append(f"error {path}: {exc}")
        return

    stats.imported += 1
    stats.details.append(f"imported metrics {path} -> id={row.pk}")


def _classify(path: Path) -> Optional[Tuple[str, str]]:
    """Return ``(kind, label)`` or ``None`` if the file should be ignored."""
    name = path.name
    if name == "metrics.json":
        return "metrics", "metrics"
    match = CALL_LOG_RE.match(name)
    if match:
        return match.group("kind").lower(), match.group("label")
    return None


def import_log_tree(
    root: Path,
    *,
    dry_run: bool = False,
    environment: Optional[str] = None,
) -> ImportStats:
    """Walk ``root/<youtube_id>/`` and import recognized JSON files."""
    stats = ImportStats()
    if not root.is_dir():
        raise CommandError(f"Log root is not a directory: {root}")

    env = (environment or "").strip().lower() or get_django_environment()

    for video_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        youtube_id = run_logging._safe(video_dir.name, "unknown")
        for path in sorted(video_dir.glob("*.json")):
            classified = _classify(path)
            if classified is None:
                continue
            kind, label = classified
            if kind == "metrics":
                _import_metrics(
                    youtube_id=youtube_id,
                    path=path,
                    dry_run=dry_run,
                    stats=stats,
                    environment=env,
                )
            else:
                _import_call_log(
                    youtube_id=youtube_id,
                    kind=kind,
                    label=label,
                    path=path,
                    dry_run=dry_run,
                    stats=stats,
                    environment=env,
                )
    return stats


class Command(BaseCommand):
    help = (
        "Import historical file-based pipeline debug logs into "
        "pipeline_debug_log. Source files are never deleted. Re-runs skip "
        "duplicate call-log payloads and unchanged metrics. Rows are stamped "
        "with the current DJANGO_ENVIRONMENT unless --environment is set."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            default=None,
            help=(
                "Root directory containing per-video log folders "
                "(default: LOG_ROOT env or logs/)."
            ),
        )
        parser.add_argument(
            "--environment",
            default=None,
            help=(
                "Environment tag to stamp on imported rows "
                "(default: current DJANGO_ENVIRONMENT)."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Scan and report without writing to the database.",
        )

    def handle(self, *args, **options):
        root = Path(options["path"]) if options["path"] else _default_log_root()
        dry_run = bool(options["dry_run"])
        environment = options["environment"]
        env_label = (
            str(environment).strip().lower()
            if environment and str(environment).strip()
            else get_django_environment()
        )
        self.stdout.write(
            f"Scanning {root.resolve()} (dry_run={dry_run}, environment={env_label})"
        )
        stats = import_log_tree(root, dry_run=dry_run, environment=env_label)
        for line in stats.details:
            self.stdout.write(line)
        summary = (
            f"imported={stats.imported} skipped={stats.skipped} "
            f"errors={stats.errors} omitted_payload={stats.omitted_payload}"
        )
        style = self.style.WARNING if stats.errors else self.style.SUCCESS
        self.stdout.write(style(summary))
        if stats.errors:
            raise CommandError(f"Import finished with {stats.errors} error(s).")
