"""Publish an approved comic run (optionally approve first)."""

from django.core.management.base import BaseCommand, CommandError

from api.comics import ComicPublishError, approve_and_publish, publish_run


class Command(BaseCommand):
    help = "Publish an approved comic run. Pass --approve to approve then publish."

    def add_arguments(self, parser):
        parser.add_argument("run_id", type=int)
        parser.add_argument(
            "--approve",
            action="store_true",
            help="Approve the run before publishing (from in_review).",
        )

    def handle(self, *args, **options):
        run_id = options["run_id"]
        try:
            if options.get("approve"):
                result = approve_and_publish(run_id)
            else:
                result = publish_run(run_id)
        except ComicPublishError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            f"Published {result['title']} slug={result['slug']} id={result['id']}"
        )
