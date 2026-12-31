"""Load the Culture People starter batch as unpublished drafts.

Default is dry-run. Pass --apply to write. Idempotent via seed_key.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from culture.models import Person, PersonSocialAccount
from culture.seed_data import STARTER_PEOPLE


class Command(BaseCommand):
    help = (
        "Load starter Culture people as unpublished drafts "
        "(default: dry-run; write with --apply)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write changes (default: dry-run).",
        )
        parser.add_argument(
            "--refresh-drafts",
            action="store_true",
            help=(
                "Update fields on existing rows that are still unpublished drafts "
                "(never touches published people)."
            ),
        )

    def handle(self, *args, **options):
        apply = options["apply"]
        refresh = options["refresh_drafts"]
        existing_keys = set(
            Person.objects.exclude(seed_key__isnull=True)
            .exclude(seed_key="")
            .values_list("seed_key", flat=True)
        )

        to_create = []
        to_refresh = []
        to_skip = []
        for entry in STARTER_PEOPLE:
            key = entry["seed_key"]
            if key in existing_keys:
                person = Person.objects.get(seed_key=key)
                if refresh and not person.is_published:
                    to_refresh.append(entry)
                else:
                    to_skip.append(key)
            else:
                to_create.append(entry)

        self.stdout.write(f"Starter batch: {len(STARTER_PEOPLE)} people")
        self.stdout.write("Mode: " + ("APPLY" if apply else "DRY-RUN"))
        if refresh:
            self.stdout.write("Refresh drafts: ON")
        self.stdout.write(f"Would create: {len(to_create)}")
        self.stdout.write(f"Would refresh drafts: {len(to_refresh)}")
        self.stdout.write(f"Would skip: {len(to_skip)}")
        for entry in to_create:
            self.stdout.write(f"  + {entry['name']} ({entry['seed_key']})")
        for entry in to_refresh:
            self.stdout.write(f"  ~ {entry['name']} ({entry['seed_key']})")
        for key in to_skip[:10]:
            self.stdout.write(f"  = {key}")
        if len(to_skip) > 10:
            self.stdout.write(f"  … {len(to_skip) - 10} more skipped")

        if not apply:
            return

        with transaction.atomic():
            created = 0
            refreshed = 0
            for entry in to_create:
                self._upsert_person(entry, create=True)
                created += 1
            for entry in to_refresh:
                self._upsert_person(entry, create=False)
                refreshed += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {created} draft(s); refreshed {refreshed} draft(s)."
            )
        )

    def _upsert_person(self, entry: dict, *, create: bool) -> Person:
        social = entry.get("social_accounts") or []
        fields = {
            "name": entry["name"],
            "slug": entry["slug"],
            "category": entry["category"],
            "known_for": entry["known_for"],
            "short_bio": entry["short_bio"],
            "connection": entry["connection"],
            "connection_note": entry.get("connection_note", ""),
            "years": entry.get("years", ""),
            "sort_order": entry.get("sort_order", 0),
            "source_urls": entry.get("source_urls", ""),
            "editorial_note": entry.get("editorial_note", ""),
            "is_published": False,
        }
        if create:
            person = Person.objects.create(seed_key=entry["seed_key"], **fields)
        else:
            person = Person.objects.get(seed_key=entry["seed_key"])
            if person.is_published:
                return person
            for key, value in fields.items():
                setattr(person, key, value)
            person.save()
            person.social_accounts.all().delete()

        for account in social:
            PersonSocialAccount.objects.create(person=person, **account)
        return person
