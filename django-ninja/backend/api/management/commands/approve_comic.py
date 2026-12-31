"""Approve a comic run that is in_review."""

from django.core.management.base import BaseCommand, CommandError

from api.comics import ComicPublishError, approve_run, run_to_api_dict


class Command(BaseCommand):
    help = "Approve a comic run (in_review → approved)."

    def add_arguments(self, parser):
        parser.add_argument("run_id", type=int)

    def handle(self, *args, **options):
        try:
            run = approve_run(options["run_id"])
        except ComicPublishError as exc:
            raise CommandError(str(exc)) from exc
        payload = run_to_api_dict(run)
        self.stdout.write(f"Approved run {payload['run_id']} status={payload['status']}")
