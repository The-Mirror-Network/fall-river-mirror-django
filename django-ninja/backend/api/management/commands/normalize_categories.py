"""Normalize Article/Transcript category FKs onto the active taxonomy pack."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from api.models import Article, Transcript
from api.models.category import UNCATEGORIZED_NAME, category_name, resolve_category


def _ensure_app_on_path() -> None:
    backend = Path(__file__).resolve().parents[3]
    s = str(backend)
    if s not in sys.path:
        sys.path.insert(0, s)


class Command(BaseCommand):
    help = (
        "Point article/transcript category FKs at CATEGORY_TAXONOMY "
        "canonical names (default: dry-run). Leaves Uncategorized alone."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Persist changes (without this flag, only report).",
        )

    def handle(self, *args, **options):
        _ensure_app_on_path()
        from app.data.taxonomies.normalize import canonicalize_category
        from app.data.taxonomies.registry import ENV_VAR, get_category_taxonomy

        tax = get_category_taxonomy()
        apply = options["apply"]
        self.stdout.write(
            f"Taxonomy {tax.id!r} via {ENV_VAR} "
            f"({len(tax.names)} names, catch_all={tax.catch_all!r})"
        )
        self.stdout.write("Mode: " + ("APPLY" if apply else "DRY-RUN"))

        mapping: Counter[tuple[str, str]] = Counter()
        article_updates: list[tuple[int, str, str]] = []
        transcript_updates: list[tuple[int, str, str]] = []

        for transcript in Transcript.objects.select_related("category").iterator():
            raw = category_name(transcript)
            if raw == UNCATEGORIZED_NAME:
                continue
            canon = canonicalize_category(
                raw, hint=transcript.video_title or ""
            )
            if canon != raw:
                mapping[(raw, canon)] += 1
                transcript_updates.append((transcript.pk, raw, canon))

        transcript_canon = {
            t.pk: canonicalize_category(
                category_name(t), hint=t.video_title or ""
            )
            if category_name(t) != UNCATEGORIZED_NAME
            else UNCATEGORIZED_NAME
            for t in Transcript.objects.select_related("category")
            .only("id", "category", "video_title")
            .iterator()
        }

        articles = Article.objects.select_related("transcript", "category")
        for article in articles.iterator():
            raw = category_name(article)
            if raw == UNCATEGORIZED_NAME:
                continue
            hints = [article.title or ""]
            tr = article.transcript
            if tr:
                hints.append(tr.video_title or "")
                hints.append(transcript_canon.get(tr.pk, category_name(tr)))
            canon = canonicalize_category(raw, hint=" ".join(hints))
            if canon != raw:
                mapping[(raw, canon)] += 1
                article_updates.append((article.pk, raw, canon))

        self.stdout.write(
            f"Articles to rewrite: {len(article_updates)}; "
            f"transcripts to rewrite: {len(transcript_updates)}"
        )
        self.stdout.write("Top mappings:")
        for (raw, canon), count in mapping.most_common(40):
            self.stdout.write(f"  {count:5d}  {raw!r}  →  {canon!r}")

        if not apply:
            distinct_after = set()
            for a in Article.objects.exclude(title="").select_related(
                "transcript", "category"
            ).iterator():
                raw = category_name(a)
                if raw == UNCATEGORIZED_NAME:
                    distinct_after.add(UNCATEGORIZED_NAME)
                    continue
                hints = [a.title or ""]
                if a.transcript_id and a.transcript:
                    hints.append(a.transcript.video_title or "")
                    hints.append(
                        transcript_canon.get(
                            a.transcript_id, category_name(a.transcript)
                        )
                    )
                distinct_after.add(
                    canonicalize_category(raw, hint=" ".join(hints))
                )
            self.stdout.write(
                f"Would leave ~{len(distinct_after)} distinct article categories "
                f"(pack size {len(tax.names)})"
            )
            return

        with transaction.atomic():
            for pk, _raw, canon in article_updates:
                Article.objects.filter(pk=pk).update(
                    category_id=resolve_category(canon).pk
                )
            for pk, _raw, canon in transcript_updates:
                Transcript.objects.filter(pk=pk).update(
                    category_id=resolve_category(canon).pk
                )

        left = (
            Article.objects.exclude(title="")
            .values_list("category__name", flat=True)
            .distinct()
            .count()
        )
        self.stdout.write(self.style.SUCCESS(f"Done. Distinct article categories: {left}"))
