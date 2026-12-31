"""Create this week's comic run (default: draw and stop at in_review)."""

from django.core.management.base import BaseCommand, CommandError

from api.comics import (
    ComicPublishError,
    approve_and_publish,
    approve_run,
    create_run,
    publish_run,
    run_to_api_dict,
)


class Command(BaseCommand):
    help = (
        "Create a comic run from one desk storyline "
        "(or the most recent open storyline when --storyline-id is omitted). "
        "Default: create + draw and stop at in_review. "
        "Use --approve --publish for the old one-shot publish."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--series",
            type=str,
            default="rats-and-chickens",
            help="Series slug (default: rats-and-chickens)",
        )
        parser.add_argument(
            "--storyline-id",
            type=int,
            help="Desk storyline id (default: most recent open, skipping sensitive)",
        )
        parser.add_argument(
            "--allow-sensitive",
            action="store_true",
            help="Allow a sensitivity-tagged storyline.",
        )
        parser.add_argument(
            "--draft",
            action="store_true",
            help="Stop after script (no draw).",
        )
        parser.add_argument(
            "--no-image",
            action="store_true",
            help="Alias for --draft (skip image generation).",
        )
        parser.add_argument(
            "--approve",
            action="store_true",
            help="Approve the run after it reaches in_review.",
        )
        parser.add_argument(
            "--publish",
            action="store_true",
            help="Publish after approve (requires --approve or an already-approved run).",
        )

    def handle(self, *args, **options):
        draw = not (options.get("draft") or options.get("no_image"))
        try:
            run = create_run(
                options.get("series") or "rats-and-chickens",
                storyline_id=options.get("storyline_id"),
                allow_sensitive=bool(options.get("allow_sensitive")),
                draw=draw,
            )
            if options.get("approve") and options.get("publish"):
                result = approve_and_publish(run.pk)
                self.stdout.write(
                    f"Published {result['title']} slug={result['slug']} id={result['id']} "
                    f"run_id={result.get('run_id')}"
                )
                return
            if options.get("approve"):
                run = approve_run(run.pk)
            if options.get("publish"):
                if run.status != "approved":
                    raise CommandError("--publish requires --approve (or an already-approved run).")
                result = publish_run(run.pk)
                self.stdout.write(
                    f"Published {result['title']} slug={result['slug']} id={result['id']}"
                )
                return
        except ComicPublishError as exc:
            raise CommandError(str(exc)) from exc

        payload = run_to_api_dict(run)
        self.stdout.write(
            f"Run {payload['run_id']} status={payload['status']} title={payload['title']}"
        )
