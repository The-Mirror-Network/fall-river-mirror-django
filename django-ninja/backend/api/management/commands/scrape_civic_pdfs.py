"""Download City Council agendas and minutes, read the pages, and store the pieces."""

from __future__ import annotations

import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.civic_documents import (
    LISTING_URL,
    CivicPdfError,
    sync_documents,
)


class Command(BaseCommand):
    help = (
        "Download City Council agenda and minutes PDFs, read the photographed "
        "pages, and store short searchable pieces."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--meetings",
            type=int,
            default=2,
            help="How many meetings to take. 0 means every meeting on the page.",
        )
        parser.add_argument(
            "--dates",
            default="",
            help="Comma-separated dates (YYYY-MM-DD). Replaces --meetings.",
        )
        parser.add_argument("--listing-url", default=LISTING_URL)
        parser.add_argument("--committee", default="City Council")
        parser.add_argument(
            "--no-ocr",
            action="store_true",
            help="Keep the city file only. Scanned pages will have no words.",
        )
        parser.add_argument(
            "--no-ingest",
            action="store_true",
            help="Download and read pages, but do not write the search pieces.",
        )
        parser.add_argument(
            "--embed",
            action="store_true",
            help="Also build the search vectors for pieces saved in this run.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Download and read again even if this file was saved before.",
        )

    def handle(self, *args, **options):
        root = Path(settings.PDF_INGEST_DIR)
        root.mkdir(parents=True, exist_ok=True)
        pid_path = root / "sync.pid"
        pid_path.write_text(str(os.getpid()))
        dates = [part.strip() for part in (options["dates"] or "").split(",") if part.strip()]
        try:
            try:
                status = sync_documents(
                    root=root,
                    meetings=options["meetings"],
                    dates=dates or None,
                    listing_url=options["listing_url"],
                    committee=options["committee"],
                    ocr=not options["no_ocr"],
                    ingest=not options["no_ingest"],
                    embed=options["embed"],
                    force=options["force"],
                )
            except CivicPdfError as exc:
                raise CommandError(str(exc)) from exc
        finally:
            if pid_path.exists() and pid_path.read_text().strip() == str(os.getpid()):
                pid_path.unlink()
        if status.get("last"):
            self.stdout.write(status["last"])
        for message in status.get("errors") or []:
            self.stderr.write(self.style.ERROR(message))
        if not status["chosen"]:
            raise CommandError("No agenda or minutes links found.")
        self.stdout.write(self.style.SUCCESS(f"Done. Files are in {root}."))
