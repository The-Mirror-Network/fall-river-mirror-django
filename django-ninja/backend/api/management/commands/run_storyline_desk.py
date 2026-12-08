"""Run the storyline desk over eligible anchors."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from api.models import StorylineDeskRun
from api.storyline_desk import desk_run_to_dict, parse_since, run_storyline_desk


class Command(BaseCommand):
    help = (
        "Run the storyline desk. Use --dry-run to adjudicate without saving. "
        "Use --backfill to replay all eligible anchors in meeting-date order."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--youtube-id",
            action="append",
            dest="youtube_ids",
            default=[],
            help="Limit to one or more youtube ids (repeatable).",
        )
        parser.add_argument(
            "--since",
            type=str,
            default="",
            help="Only anchors with meeting date on/after YYYY-MM-DD.",
        )
        parser.add_argument(
            "--backfill",
            action="store_true",
            help="Replay all eligible stored anchors chronologically.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Call the LLM and report without writing storylines.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Max eligible anchors to consider.",
        )

    def handle(self, *args, **options):
        since = parse_since(options.get("since"))
        if options.get("since") and since is None:
            raise CommandError("--since must be YYYY-MM-DD")
        trigger = (
            StorylineDeskRun.Trigger.BACKFILL
            if options.get("backfill")
            else StorylineDeskRun.Trigger.COMMAND
        )
        result = run_storyline_desk(
            youtube_ids=options.get("youtube_ids") or None,
            since=since,
            limit=options.get("limit"),
            backfill=bool(options.get("backfill")),
            dry_run=bool(options.get("dry_run")),
            trigger=trigger,
        )
        if isinstance(result, dict):
            self.stdout.write(json.dumps(result, indent=2, default=str))
            return
        payload = desk_run_to_dict(result)
        self.stdout.write(json.dumps(payload, indent=2, default=str))
        if result.status == StorylineDeskRun.Status.FAILED:
            raise CommandError(result.error or "storyline desk failed")
