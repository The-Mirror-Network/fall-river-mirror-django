"""Revise a comic run script with feedback."""

from django.core.management.base import BaseCommand, CommandError

from api.comics import ComicPublishError, revise_run, run_to_api_dict


class Command(BaseCommand):
    help = 'Revise a comic run: revise_comic <run_id> --feedback "..." [--panels 2,3]'

    def add_arguments(self, parser):
        parser.add_argument("run_id", type=int)
        parser.add_argument("--feedback", type=str, required=True)
        parser.add_argument(
            "--panels",
            type=str,
            default="",
            help="Comma-separated 1-based panel numbers to focus on (e.g. 2,3).",
        )

    def handle(self, *args, **options):
        panels = None
        raw = (options.get("panels") or "").strip()
        if raw:
            try:
                # CLI uses 1-based; service/creator use 0-based indices.
                panels = [int(p.strip()) - 1 for p in raw.split(",") if p.strip()]
            except ValueError as exc:
                raise CommandError("Invalid --panels; use comma-separated integers.") from exc
        try:
            run = revise_run(options["run_id"], options["feedback"], panels=panels)
        except ComicPublishError as exc:
            raise CommandError(str(exc)) from exc
        payload = run_to_api_dict(run)
        self.stdout.write(
            f"Revised run {payload['run_id']} status={payload['status']} revision={payload['revision']}"
        )
