"""Archive or delete old extract/article pipeline debug log rows.

Default (no ``--archive`` / ``--delete``): dry-run report of candidate rows.
Metrics rows are never touched by this command.

By default only the current ``DJANGO_ENVIRONMENT`` is scoped; pass
``--environment all`` to act across every environment.
"""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from api.models import PipelineDebugLog, PipelineDebugLogArchive
from app.django_environment import get_django_environment


def _candidate_qs(days: int, environment: str):
    cutoff = timezone.now() - timedelta(days=days)
    qs = PipelineDebugLog.objects.filter(
        kind__in=("extract", "article"),
        created_at__lt=cutoff,
    )
    if environment != "all":
        qs = qs.filter(environment=environment)
    return qs


def _archive_rows(qs) -> tuple[int, int]:
    """Move matching hot rows into ``PipelineDebugLogArchive``; return counts."""
    archived = 0
    bytes_moved = 0
    for row in qs.iterator():
        with transaction.atomic():
            PipelineDebugLogArchive.objects.create(
                original_id=row.pk,
                environment=row.environment,
                youtube_id=row.youtube_id,
                kind=row.kind,
                label=row.label,
                run_id=row.run_id,
                pipeline_run_id=row.pipeline_run_id,
                article_id=row.article_id,
                status=row.status,
                started_at=row.started_at,
                created_at=row.created_at,
                metrics=row.metrics,
                payload=row.payload,
                payload_codec=row.payload_codec,
                payload_sha256=row.payload_sha256,
                payload_bytes=row.payload_bytes,
                payload_uncompressed_bytes=row.payload_uncompressed_bytes,
                payload_omitted_reason=row.payload_omitted_reason,
            )
            bytes_moved += int(row.payload_bytes or 0)
            row.delete()
            archived += 1
    return archived, bytes_moved


class Command(BaseCommand):
    help = (
        "Retention for extract/article pipeline debug logs older than N days. "
        "Default is a dry-run report. Pass --archive to move rows into "
        "pipeline_debug_log_archive, or --delete to hard-delete them. "
        "Defaults to the current DJANGO_ENVIRONMENT; use --environment all "
        "for every environment. Metrics rows are never archived or deleted."
    )

    def add_arguments(self, parser):
        default_days = int(
            getattr(settings, "PIPELINE_LOG_PAYLOAD_RETENTION_DAYS", 30)
        )
        parser.add_argument(
            "--days",
            type=int,
            default=default_days,
            help=(
                "Act on extract/article rows older than this many days "
                f"(default {default_days}; 0 disables)."
            ),
        )
        parser.add_argument(
            "--environment",
            default=None,
            help=(
                "Scope to this environment tag, or 'all' for every environment "
                "(default: current DJANGO_ENVIRONMENT)."
            ),
        )
        parser.add_argument(
            "--archive",
            action="store_true",
            help="Move matching hot rows into PipelineDebugLogArchive.",
        )
        parser.add_argument(
            "--delete",
            action="store_true",
            help="Hard-delete matching hot rows.",
        )

    def handle(self, *args, **options):
        days = options["days"]
        do_archive = options["archive"]
        do_delete = options["delete"]
        if do_archive and do_delete:
            raise CommandError("Pass only one of --archive or --delete.")

        environment = options["environment"]
        if environment is None or not str(environment).strip():
            environment = get_django_environment()
        else:
            environment = str(environment).strip().lower()

        if days <= 0:
            self.stdout.write("Retention disabled (--days <= 0); nothing to do.")
            return

        qs = _candidate_qs(days, environment)
        count = qs.count()
        bytes_total = qs.aggregate(total=Sum("payload_bytes"))["total"] or 0
        env_label = environment

        if not do_archive and not do_delete:
            self.stdout.write(
                self.style.WARNING(
                    f"Dry run: {count} extract/article row(s) older than "
                    f"{days} day(s) (~{bytes_total} compressed payload bytes) "
                    f"[environment={env_label}]. "
                    "Pass --archive to move them to pipeline_debug_log_archive, "
                    "or --delete to hard-delete them. Metrics rows are never touched."
                )
            )
            return

        if do_archive:
            archived, bytes_moved = _archive_rows(qs)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Archived {archived} row(s) (~{bytes_moved} compressed bytes) "
                    f"older than {days} day(s) [environment={env_label}]."
                )
            )
            return

        deleted, _ = qs.delete()
        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted {deleted} row(s) older than {days} day(s) "
                f"(~{bytes_total} compressed bytes released) "
                f"[environment={env_label}]."
            )
        )
