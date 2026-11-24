from django.core.management.base import BaseCommand, CommandError

from api.embeddings import EmbeddingError
from api.rag_constants import ALL_SOURCES
from api.vector_write import embed_source


class Command(BaseCommand):
    help = "Embed RAG rows (anchors, articles, transcript chunks, minutes, agendas) into pgvector."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            choices=["all", *ALL_SOURCES],
            default="all",
        )
        parser.add_argument("--limit", type=int, default=None)
        parser.add_argument(
            "--reembed",
            action="store_true",
            help="Replace existing vectors, not only NULL rows.",
        )

    def handle(self, *args, **options):
        sources = ALL_SOURCES if options["source"] == "all" else (options["source"],)
        total = 0
        try:
            for source in sources:
                count = embed_source(
                    source,
                    reembed=options["reembed"],
                    limit=options["limit"],
                )
                total += count
                self.stdout.write(self.style.SUCCESS(f"{source}: embedded {count}"))
        except EmbeddingError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Done. {total} rows updated."))
