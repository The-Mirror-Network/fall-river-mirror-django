"""Publish this week's Rats and Chickens strip from recent civic anchors."""

from django.core.management.base import BaseCommand, CommandError

from api.comics import ComicPublishError, publish_rats_and_chickens


class Command(BaseCommand):
    help = (
        "Write this week's Rats and Chickens strip from the past 7 days of anchors "
        "(or one source article with --from-id / --from-slug)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--from-id", type=int, help="Riff on one article id")
        parser.add_argument("--from-slug", type=str, help="Riff on one article slug")
        parser.add_argument(
            "--no-image",
            action="store_true",
            help="Skip image generation (row only).",
        )

    def handle(self, *args, **options):
        try:
            result = publish_rats_and_chickens(
                from_id=options.get("from_id"),
                from_slug=options.get("from_slug"),
                no_image=bool(options.get("no_image")),
            )
        except ComicPublishError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Created {result['title']} slug={result['slug']} id={result['id']}")
        if result.get("image"):
            self.stdout.write(f"Saved cartoon for {result['slug']}")
