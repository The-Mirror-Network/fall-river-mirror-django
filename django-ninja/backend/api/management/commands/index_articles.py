"""Index titled articles into the Typesense ``articles`` collection."""

from django.core.management.base import BaseCommand

from api.typesense_articles import index_articles


class Command(BaseCommand):
    help = "Upsert titled articles into Typesense (recreates the collection if the schema changed)."

    def handle(self, *args, **options):
        count = index_articles()
        self.stdout.write(self.style.SUCCESS(f"Indexed {count} articles into Typesense."))
