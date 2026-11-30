"""Export pipeline debug log payloads as pretty JSON files."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from api.models import PipelineDebugLog
from app.agent_kit.utility_classes.run_logging import decompress_payload_bytes
from app.django_environment import get_django_environment


class Command(BaseCommand):
    help = (
        "Write decompressed pipeline debug JSON files for matching rows. "
        "Metrics rows export their metrics JSONField as metrics.json. "
        "Defaults to the current DJANGO_ENVIRONMENT; pass --environment all "
        "to include every environment."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--id",
            dest="ids",
            action="append",
            type=int,
            default=[],
            help="PipelineDebugLog primary key (repeatable).",
        )
        parser.add_argument(
            "--youtube-id",
            dest="youtube_ids",
            action="append",
            default=[],
            help="Filter by youtube_id (repeatable).",
        )
        parser.add_argument(
            "--environment",
            default=None,
            help=(
                "Filter by environment tag, or 'all' for every environment "
                "(default: current DJANGO_ENVIRONMENT)."
            ),
        )
        parser.add_argument(
            "--outdir",
            default=".",
            help="Directory to write files into (default: cwd).",
        )

    def handle(self, *args, **options):
        ids = options["ids"] or []
        youtube_ids = options["youtube_ids"] or []
        if not ids and not youtube_ids:
            raise CommandError("Provide --id and/or --youtube-id.")

        outdir = Path(options["outdir"])
        outdir.mkdir(parents=True, exist_ok=True)

        environment = options["environment"]
        if environment is None or not str(environment).strip():
            environment = get_django_environment()
        else:
            environment = str(environment).strip().lower()

        qs = PipelineDebugLog.objects.all()
        if environment != "all":
            qs = qs.filter(environment=environment)
        if ids:
            qs = qs.filter(pk__in=ids)
        if youtube_ids:
            qs = qs.filter(youtube_id__in=youtube_ids)

        written = 0
        for row in qs.iterator():
            folder = outdir / row.youtube_id
            folder.mkdir(parents=True, exist_ok=True)

            if row.kind == "metrics":
                data = row.metrics if isinstance(row.metrics, dict) else {}
                path = folder / "metrics.json"
                path.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2, default=str)
                    + "\n",
                    encoding="utf-8",
                )
                written += 1
                self.stdout.write(str(path))
                continue

            if not row.payload:
                self.stdout.write(
                    self.style.WARNING(
                        f"skip id={row.pk}: no payload "
                        f"({row.payload_omitted_reason or 'empty'})"
                    )
                )
                continue

            data = decompress_payload_bytes(
                bytes(row.payload), row.payload_codec or "gzip"
            )
            if data is None:
                self.stdout.write(
                    self.style.WARNING(f"skip id={row.pk}: decompress failed")
                )
                continue

            ts = ""
            if row.started_at is not None:
                ts = row.started_at.isoformat().replace(":", "-")
            elif row.created_at is not None:
                ts = row.created_at.isoformat().replace(":", "-")
            else:
                ts = "unknown"
            filename = f"{ts}_{row.kind}_{row.label or 'main'}.json"
            path = folder / filename
            path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n",
                encoding="utf-8",
            )
            written += 1
            self.stdout.write(str(path))

        self.stdout.write(self.style.SUCCESS(f"Wrote {written} file(s) to {outdir}"))
