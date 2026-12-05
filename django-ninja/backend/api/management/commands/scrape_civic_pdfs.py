"""Download a few City Council agendas and minutes, read the pages, and store the pieces."""

from __future__ import annotations

import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.civic_documents import (
    LISTING_URL,
    CivicPdfError,
    download_pdf,
    fetch_listing,
    file_name_for,
    load_manifest,
    ocr_pdf,
    parse_civic_listing,
    save_manifest,
    select_documents,
)
from api.rag_constants import SOURCE_AGENDAS, SOURCE_MINUTES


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
        manifest_path = root / "manifest.json"
        manifest = load_manifest(manifest_path)
        dates = [part.strip() for part in (options["dates"] or "").split(",") if part.strip()]
        try:
            page = fetch_listing(options["listing_url"])
            found = parse_civic_listing(page, options["listing_url"])
        except CivicPdfError as exc:
            raise CommandError(str(exc)) from exc
        chosen = select_documents(found, meetings=options["meetings"], dates=dates or None)
        if not chosen:
            raise CommandError("No agenda or minutes links found.")
        meetings = sorted({doc.meeting_date for doc in chosen})
        self.stdout.write(f"Found {len(found)} documents. Working on {len(chosen)} from {', '.join(meetings)}.")
        for doc in chosen:
            try:
                self._one(doc, root, manifest, options)
            except (CivicPdfError, subprocess.CalledProcessError, OSError) as exc:
                self.stderr.write(self.style.ERROR(f"{doc.meeting_date} {doc.label}: {exc}"))
            save_manifest(manifest_path, manifest)
        self.stdout.write(self.style.SUCCESS(f"Done. Files are in {root}."))

    def _one(self, doc, root: Path, manifest: dict, options: dict) -> None:
        dest = root / doc.kind / file_name_for(doc)
        entry = manifest.get(doc.url) or {}
        if options["force"] or not dest.exists() or not entry.get("sha256"):
            digest = download_pdf(doc.url, dest)
            self.stdout.write(f"Saved {doc.kind} {doc.meeting_date} {doc.label} ({dest.stat().st_size} bytes)")
        else:
            digest = entry["sha256"]
            self.stdout.write(f"Already saved {doc.kind} {doc.meeting_date} {doc.label}")
        readable = dest
        if not options["no_ocr"]:
            ocr_dest = dest.with_suffix(".ocr.pdf")
            if options["force"] or entry.get("ocr_for_sha256") != digest or not ocr_dest.exists():
                self.stdout.write(f"Reading pages {ocr_dest.name}")
                ocr_pdf(dest, ocr_dest)
            readable = ocr_dest
        manifest[doc.url] = {
            "url": doc.url,
            "sha256": digest,
            "kind": doc.kind,
            "meeting_date": doc.meeting_date,
            "meeting_note": doc.meeting_note,
            "label": doc.label,
            "path": str(dest),
            "ocr_path": str(readable) if readable != dest else "",
            "ocr_for_sha256": digest if readable != dest else "",
        }
        if options["no_ingest"]:
            return
        pieces, pages, characters = store_chunks(
            readable,
            kind=doc.kind,
            meeting_date=doc.meeting_date,
            committee_name=options["committee"],
        )
        self.stdout.write(
            f"Stored {pieces} pieces from {pages} pages ({characters} characters) for {doc.meeting_date} {doc.label}"
        )
        if options["embed"] and pieces:
            from api.embeddings import EmbeddingError
            from api.models import AgendaChunk, MeetingMinuteChunk
            from api.vector_write import embed_queryset

            model = AgendaChunk if doc.kind == SOURCE_AGENDAS else MeetingMinuteChunk
            try:
                count = embed_queryset(model.objects.filter(source_path=str(readable.resolve())))
            except EmbeddingError as exc:
                self.stderr.write(self.style.ERROR(f"Could not build search vectors: {exc}"))
                return
            self.stdout.write(f"Search vectors written for {count} pieces")


def store_chunks(path: Path, *, kind: str, meeting_date: str, committee_name: str) -> tuple[int, int, int]:
    from api.chunking import chunk_pdf_pages, extract_pdf_pages
    from api.models import AgendaChunk, MeetingMinuteChunk
    from api.models.category import resolve_category

    model = AgendaChunk if kind == SOURCE_AGENDAS else MeetingMinuteChunk
    source_path = str(Path(path).resolve())
    pages = extract_pdf_pages(source_path)
    pieces = chunk_pdf_pages(pages)
    committee = resolve_category(committee_name) if committee_name else None
    model.objects.filter(source_path=source_path).delete()
    model.objects.bulk_create(
        [
            model(
                source_path=source_path,
                meeting_date=meeting_date,
                committee=committee,
                page_number=piece.page_number,
                chunk_index=piece.chunk_index,
                text=piece.text,
            )
            for piece in pieces
        ]
    )
    characters = sum(len(text) for _, text in pages)
    return len(pieces), len(pages), characters
