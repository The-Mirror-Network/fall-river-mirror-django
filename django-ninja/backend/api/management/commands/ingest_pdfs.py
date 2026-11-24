from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from api.chunking import chunk_pdf_pages, extract_pdf_pages
from api.models import AgendaChunk, MeetingMinuteChunk
from api.models.category import resolve_category
from api.rag_constants import SOURCE_AGENDAS, SOURCE_MINUTES


class Command(BaseCommand):
    help = "Extract and chunk meeting-minute or agenda PDFs into their pgvector tables."

    def add_arguments(self, parser):
        parser.add_argument("--kind", choices=[SOURCE_MINUTES, SOURCE_AGENDAS], required=True)
        parser.add_argument("--path", required=True, help="PDF file or directory of PDFs")
        parser.add_argument("--meeting-date", default="", help="MM-DD-YYYY or YYYY-MM-DD")
        parser.add_argument("--committee", default="", help="Category / committee display name")

    def handle(self, *args, **options):
        root = Path(options["path"]).expanduser()
        if not root.exists():
            raise CommandError(f"Path not found: {root}")
        files = [root] if root.is_file() else sorted(root.glob("*.pdf"))
        if not files:
            raise CommandError(f"No PDF files under {root}")
        kind = options["kind"]
        model = MeetingMinuteChunk if kind == SOURCE_MINUTES else AgendaChunk
        committee = resolve_category(options["committee"]) if options["committee"] else None
        meeting_date = (options["meeting_date"] or "").strip()
        created = 0
        for pdf in files:
            if pdf.suffix.lower() != ".pdf":
                continue
            source_path = str(pdf.resolve())
            model.objects.filter(source_path=source_path).delete()
            pages = extract_pdf_pages(source_path)
            pieces = chunk_pdf_pages(pages)
            rows = [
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
            model.objects.bulk_create(rows)
            created += len(rows)
            self.stdout.write(f"{pdf.name}: {len(rows)} chunks")
        self.stdout.write(self.style.SUCCESS(f"Ingested {created} {kind} chunks."))
