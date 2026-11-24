from django.core.management.base import BaseCommand

from api.chunking import chunk_transcript_content
from api.models import Transcript, TranscriptChunk


class Command(BaseCommand):
    help = "Split transcript.content into transcript_chunks rows (does not embed)."

    def add_arguments(self, parser):
        parser.add_argument("--youtube-id", default="")
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Delete existing chunks for each selected transcript before rewriting.",
        )

    def handle(self, *args, **options):
        qs = Transcript.objects.exclude(content="").select_related("category")
        youtube_id = (options["youtube_id"] or "").strip()
        if youtube_id:
            qs = qs.filter(youtube_id=youtube_id)
        created = 0
        skipped = 0
        for transcript in qs.iterator():
            existing = TranscriptChunk.objects.filter(transcript=transcript)
            if existing.exists() and not options["replace"]:
                skipped += 1
                continue
            if options["replace"]:
                existing.delete()
            pieces = chunk_transcript_content(transcript.content)
            rows = [
                TranscriptChunk(
                    transcript=transcript,
                    chunk_index=piece.chunk_index,
                    text=piece.text,
                    start_char=piece.start_char,
                    end_char=piece.end_char,
                    start_seconds=piece.start_seconds,
                    end_seconds=piece.end_seconds,
                    meeting_date=transcript.meeting_date or "",
                    committee=transcript.category,
                )
                for piece in pieces
            ]
            TranscriptChunk.objects.bulk_create(rows)
            created += len(rows)
        self.stdout.write(
            self.style.SUCCESS(
                f"Wrote {created} transcript chunks ({skipped} transcripts skipped)."
            )
        )
