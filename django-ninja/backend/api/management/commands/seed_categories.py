"""Reseed content_categories from the active CATEGORY_TAXONOMY pack.

Never wipes the table (that would fight category FKs). Upserts pack names plus
Uncategorized, then deletes leftover names — those deletes reassign articles
and transcripts to Uncategorized.
"""

from __future__ import annotations

import sys
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from api.models import Category
from api.models.category import UNCATEGORIZED_NAME


def _ensure_app_on_path() -> None:
    backend = Path(__file__).resolve().parents[3]
    s = str(backend)
    if s not in sys.path:
        sys.path.insert(0, s)


class Command(BaseCommand):
    help = (
        "Upsert CATEGORY_TAXONOMY names plus Uncategorized into "
        "content_categories (default: dry-run)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write changes (default: dry-run).",
        )

    def handle(self, *args, **options):
        _ensure_app_on_path()
        from app.data.taxonomies.registry import ENV_VAR, get_category_taxonomy

        tax = get_category_taxonomy()
        apply = options["apply"]
        existing = list(Category.objects.order_by("name").values_list("name", flat=True))
        keep = set(tax.names) | {UNCATEGORIZED_NAME}
        to_remove = [n for n in existing if n not in keep]
        to_add = [n for n in list(tax.names) + [UNCATEGORIZED_NAME] if n not in set(existing)]

        self.stdout.write(
            f"Taxonomy {tax.id!r} via {ENV_VAR} ({len(tax.names)} names + Uncategorized)"
        )
        self.stdout.write(f"Existing lookup rows: {len(existing)}")
        self.stdout.write("Mode: " + ("APPLY" if apply else "DRY-RUN"))
        self.stdout.write(f"Would remove {len(to_remove)}; would add {len(to_add)}")
        for name in to_remove[:20]:
            self.stdout.write(f"  - {name}")
        if len(to_remove) > 20:
            self.stdout.write(f"  … {len(to_remove) - 20} more")
        for name in to_add[:20]:
            self.stdout.write(f"  + {name}")
        if len(to_add) > 20:
            self.stdout.write(f"  … {len(to_add) - 20} more")

        if not apply:
            return

        now = timezone.now()
        with transaction.atomic():
            for name in list(tax.names) + [UNCATEGORIZED_NAME]:
                Category.objects.get_or_create(
                    name=name, defaults={"created_at": now}
                )
            extra = Category.objects.exclude(name__in=keep)
            deleted, _ = extra.delete()
        self.stdout.write(
            self.style.SUCCESS(
                f"Upserted {len(keep)} names; removed {deleted} leftover row(s)"
            )
        )
