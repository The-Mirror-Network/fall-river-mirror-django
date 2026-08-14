"""Import legacy SQLite data into Django ORM + Postgres.

One-way, import-only migration for the Fall River Mirror ``fr-mirror.db`` file.
Copy the database from the droplet, run this command against Postgres, then
rebuild the static site. The two databases are not linked — see
``docs/MIGRATION_PLAN.md`` for the full slice-by-slice plan.

Usage::

    python manage.py migrate_sqlite_to_postgres --sqlite-path /path/to/fr-mirror.db

    # Preview counts without writing (rolls back the transaction)
    python manage.py migrate_sqlite_to_postgres --sqlite-path /path/to/fr-mirror.db --dry-run

    # Import a subset of tables (respect dependency order)
    python manage.py migrate_sqlite_to_postgres --tables transcripts,journalists,articles

Environment:

    ``SQLITE_SOURCE_PATH`` — default path when ``--sqlite-path`` is omitted.

SQLite → Django table mapping:

    ===================  =========================  ======================================
    ``--tables`` key     SQLite source              Django model / notes
    ===================  =========================  ======================================
    ``committees``       *(none — seeded)*           ``Committee`` from canonical WP list
    ``transcripts``      ``transcripts``            ``Transcript``
    ``journalists``      ``journalists``            ``Journalist``
    ``tones``            ``tones``                  ``Tone``
    ``categories``       ``categories``             ``ArticleType`` (renamed in Django)
    ``articles``         ``articles``               ``Article``
    ``video_queue``      ``video_queue``            ``VideoQueue``
    ``anchors``          ``anchors``                ``Anchor`` (FK → ``Transcript.youtube_id``)
    ``fact_check_removals`` ``fact_check_removals`` ``FactCheckRemoval``
    ``spelling_corrections`` ``spelling_corrections`` ``SpellingCorrection``
    ``art``              ``art``                    ``Art`` (includes ``image_data`` BLOB)
    ===================  =========================  ======================================

Import order matters: ``articles`` expects ``transcripts`` and ``journalists`` to
already exist in Postgres. The default ``--tables`` value runs importers in a safe
order inside a single atomic transaction.

Row strategy:

    - Primary keys from SQLite are preserved via ``update_or_create(id=...)``.
    - Re-running the command is idempotent — existing rows are updated, not duplicated.
    - Missing FK targets (e.g. orphaned ``transcript_id``) log a warning and store NULL.
    - Article slugs are regenerated with ``make_article_slug(title, id)``.
"""

import sqlite3
from datetime import datetime
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.data.committees import CANONICAL_COMMITTEE_NAMES
from api.models.anchor import Anchor
from api.models.art import Art
from api.models.article import Article, make_article_slug
from api.models.category import Category as Committee
from api.models.category import UNCATEGORIZED_NAME, resolve_category
from api.models.fact_check_removal import FactCheckRemoval
from api.models.reference import ArticleType, Journalist, Tone
from api.models.spelling_correction import SpellingCorrection
from api.models.transcript import Transcript
from api.models.video_queue import VideoQueue


def parse_datetime(value: Any) -> datetime | None:
    """Parse a SQLite TEXT/datetime value into a timezone-naive ``datetime``."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def sqlite_bool(value: Any, *, default: bool = False) -> bool:
    """Coerce SQLite INTEGER 0/1 (or NULL) to bool."""
    if value is None:
        return default
    return bool(value)


class Command(BaseCommand):
    """Django management command: ``migrate_sqlite_to_postgres``."""

    help = "Import SQLite tables into Postgres (transcripts, articles, reference data, …)."

    def add_arguments(self, parser):
        """Register CLI flags for source path, table selection, dry-run, and error handling."""
        parser.add_argument(
            "--sqlite-path",
            default=None,
            help="Path to fr-mirror.db (default: SQLITE_SOURCE_PATH env var)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report counts without writing to Postgres",
        )
        parser.add_argument(
            "--tables",
            default=(
                "committees,transcripts,video_queue,journalists,tones,categories,"
                "articles,anchors,fact_check_removals,spelling_corrections,art"
            ),
            help=(
                "Comma-separated tables to import "
                "(default: committees,transcripts,video_queue,journalists,tones,"
                "categories,articles,anchors,fact_check_removals,spelling_corrections,art)"
            ),
        )
        parser.add_argument(
            "--skip-errors",
            action="store_true",
            help="Log row errors and continue instead of aborting",
        )

    def handle(self, *args, **options):
        """Open SQLite read-only, run selected importers, print per-table stats.

        All importers run inside ``transaction.atomic()``. A ``--dry-run`` forces
        rollback after counting so Postgres is unchanged.
        """
        sqlite_path = options["sqlite_path"]
        if not sqlite_path:
            import os

            sqlite_path = os.environ.get("SQLITE_SOURCE_PATH")
        if not sqlite_path:
            raise CommandError("Provide --sqlite-path or set SQLITE_SOURCE_PATH")

        tables = {t.strip() for t in options["tables"].split(",") if t.strip()}
        dry_run = options["dry_run"]
        skip_errors = options["skip_errors"]

        self.stdout.write(f"Reading SQLite: {sqlite_path}")
        conn = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row

        stats: dict[str, dict[str, int]] = {}

        try:
            with transaction.atomic():
                if "committees" in tables:
                    stats["committees"] = self._import_committees(
                        dry_run=dry_run, skip_errors=skip_errors
                    )
                if "transcripts" in tables:
                    stats["transcripts"] = self._import_transcripts(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "video_queue" in tables:
                    stats["video_queue"] = self._import_video_queue(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "journalists" in tables:
                    stats["journalists"] = self._import_journalists(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "tones" in tables:
                    stats["tones"] = self._import_tones(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "categories" in tables:
                    stats["categories"] = self._import_article_types(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "articles" in tables:
                    stats["articles"] = self._import_articles(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "anchors" in tables:
                    stats["anchors"] = self._import_anchors(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "fact_check_removals" in tables:
                    stats["fact_check_removals"] = self._import_fact_check_removals(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "spelling_corrections" in tables:
                    stats["spelling_corrections"] = self._import_spelling_corrections(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if "art" in tables:
                    stats["art"] = self._import_art(
                        conn, dry_run=dry_run, skip_errors=skip_errors
                    )
                if dry_run:
                    transaction.set_rollback(True)
        finally:
            conn.close()

        for table, counts in stats.items():
            self.stdout.write(
                self.style.SUCCESS(
                    f"{table}: created={counts['created']} "
                    f"updated={counts['updated']} skipped={counts['skipped']} "
                    f"errors={counts['errors']}"
                )
            )

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run — no changes committed"))

    def _import_committees(
        self, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        """Seed ``Committee`` rows from the canonical WordPress taxonomy list.

        Unlike other importers, committees are not read from SQLite — they come
        from ``api.data.committees.CANONICAL_COMMITTEE_NAMES``.

        Returns a counts dict with keys ``created``, ``updated``, ``skipped``,
        and ``errors``.
        """
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        self.stdout.write(
            f"Seeding {len(CANONICAL_COMMITTEE_NAMES)} committee(s) + Uncategorized"
        )

        for name in list(CANONICAL_COMMITTEE_NAMES) + [UNCATEGORIZED_NAME]:
            try:
                if dry_run:
                    counts["created"] += 1
                    continue
                _, created = Committee.objects.update_or_create(
                    name=name, defaults={}
                )
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"committee name={name!r}: {exc}")
                if not skip_errors:
                    raise

        return counts

    def _import_transcripts(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        """Import all rows from SQLite ``transcripts`` into ``Transcript``.

        Preserves integer primary keys. Date columns ``yt_published_date`` and
        ``fetch_date`` are parsed with :func:`parse_datetime`; ``meeting_date``
        remains plain text as stored in SQLite.
        """
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        rows = conn.execute("SELECT * FROM transcripts ORDER BY id").fetchall()
        self.stdout.write(f"Found {len(rows)} transcript row(s)")

        for row in rows:
            try:
                row_id = row["id"]
                defaults = {
                    "category": resolve_category(row["committee"] or ""),
                    "youtube_id": row["youtube_id"] or "",
                    "content": row["content"] or "",
                    "meeting_date": row["meeting_date"] or "",
                    "yt_published_date": parse_datetime(row["yt_published_date"]),
                    "fetch_date": parse_datetime(row["fetch_date"]),
                    "model": row["model"] or "",
                    "video_title": row["video_title"] or "",
                    "video_duration_seconds": row["video_duration_seconds"],
                    "video_duration_formatted": row["video_duration_formatted"] or "",
                    "video_channel": row["video_channel"] or "",
                    "view_count": row["view_count"],
                    "like_count": row["like_count"],
                    "comment_count": row["comment_count"],
                }
                if dry_run:
                    counts["created"] += 1
                    continue

                _, created = Transcript.objects.update_or_create(
                    id=row_id, defaults=defaults
                )
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"transcript id={row['id']}: {exc}")
                if not skip_errors:
                    raise

        return counts

    def _import_video_queue(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        rows = conn.execute("SELECT * FROM video_queue ORDER BY id").fetchall()
        self.stdout.write(f"Found {len(rows)} video_queue row(s)")

        for row in rows:
            try:
                row_id = row["id"]
                flag = row["transcript_available"]
                if flag is None:
                    transcript_available = False
                else:
                    transcript_available = bool(flag)

                defaults = {
                    "youtube_id": row["youtube_id"] or "",
                    "transcript_available": transcript_available,
                }
                if dry_run:
                    counts["created"] += 1
                    continue

                _, created = VideoQueue.objects.update_or_create(
                    id=row_id, defaults=defaults
                )
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"video_queue id={row['id']}: {exc}")
                if not skip_errors:
                    raise

        return counts

    def _import_anchors(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        rows = conn.execute("SELECT * FROM anchors ORDER BY id").fetchall()
        self.stdout.write(f"Found {len(rows)} anchor row(s)")

        for row in rows:
            try:
                row_id = row["id"]
                created_at = parse_datetime(row["created_at"])
                if created_at is None:
                    self.stderr.write(
                        self.style.WARNING(
                            f"anchor id={row_id}: unparseable created_at "
                            f"{row['created_at']!r} — using epoch"
                        )
                    )
                    created_at = datetime(1970, 1, 1)

                youtube_id = row["youtube_id"] or ""
                transcript = None
                if youtube_id:
                    transcript = Transcript.objects.filter(youtube_id=youtube_id).first()
                    if transcript is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"anchor id={row_id}: youtube_id={youtube_id!r} "
                                "not found on transcript — setting NULL"
                            )
                        )

                defaults = {
                    "transcript": transcript,
                    "run_id": row["run_id"] or "",
                    "doc_type": row["doc_type"] or "",
                    "timestamp_string": row["timestamp_string"] or "",
                    "timestamp_seconds": row["timestamp_seconds"],
                    "anchor_headline": row["anchor_headline"] or "",
                    "anchor_text": row["anchor_text"] or "",
                    "has_official_vote": sqlite_bool(row["has_official_vote"]),
                    "has_official_roll_call": sqlite_bool(row["has_official_roll_call"]),
                    "has_voting_roll_call": sqlite_bool(row["has_voting_roll_call"]),
                    "has_attendance_roll_call": sqlite_bool(
                        row["has_attendance_roll_call"]
                    ),
                    "roll_call_type": row["roll_call_type"] or "none",
                    "fact_check_note": row["fact_check_note"] or "",
                    "text_to_embed": row["text_to_embed"] or "",
                    "extractor_name": row["extractor_name"] or "",
                    "model": row["model"] or "",
                    "created_at": created_at,
                    "embedded_at": parse_datetime(row["embedded_at"]),
                    "embedding_id": row["embedding_id"] or "",
                }
                if dry_run:
                    counts["created"] += 1
                    continue

                _, created = Anchor.objects.update_or_create(
                    id=row_id, defaults=defaults
                )
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"anchor id={row['id']}: {exc}")
                if not skip_errors:
                    raise

        return counts

    def _import_fact_check_removals(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        rows = conn.execute("SELECT * FROM fact_check_removals ORDER BY id").fetchall()
        self.stdout.write(f"Found {len(rows)} fact_check_removals row(s)")

        for row in rows:
            try:
                row_id = row["id"]
                created_at = parse_datetime(row["created_at"])
                if created_at is None:
                    self.stderr.write(
                        self.style.WARNING(
                            f"fact_check_removals id={row_id}: unparseable created_at "
                            f"{row['created_at']!r} — using epoch"
                        )
                    )
                    created_at = datetime(1970, 1, 1)

                youtube_id = row["youtube_id"] or ""
                transcript = None
                if youtube_id:
                    transcript = Transcript.objects.filter(youtube_id=youtube_id).first()
                    if transcript is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"fact_check_removals id={row_id}: youtube_id={youtube_id!r} "
                                "not found on transcript — setting NULL"
                            )
                        )

                anchor = None
                anchor_id = row["anchor_id"]
                if anchor_id is not None:
                    anchor = Anchor.objects.filter(id=anchor_id).first()
                    if anchor is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"fact_check_removals id={row_id}: anchor_id={anchor_id} "
                                "not found — setting NULL"
                            )
                        )

                defaults = {
                    "transcript": transcript,
                    "run_id": row["run_id"] or "",
                    "kind": row["kind"] or "removed",
                    "anchor": anchor,
                    "original_timestamp_string": row["original_timestamp_string"] or "",
                    "original_anchor_headline": row["original_anchor_headline"] or "",
                    "original_anchor_text": row["original_anchor_text"] or "",
                    "audit_note": row["audit_note"] or "",
                    "extractor_name": row["extractor_name"] or "",
                    "model": row["model"] or "",
                    "created_at": created_at,
                }
                if dry_run:
                    counts["created"] += 1
                    continue

                _, created = FactCheckRemoval.objects.update_or_create(
                    id=row_id, defaults=defaults
                )
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"fact_check_removals id={row['id']}: {exc}")
                if not skip_errors:
                    raise

        return counts

    def _import_spelling_corrections(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        rows = conn.execute("SELECT * FROM spelling_corrections ORDER BY id").fetchall()
        self.stdout.write(f"Found {len(rows)} spelling_corrections row(s)")

        for row in rows:
            try:
                row_id = row["id"]
                created_at = parse_datetime(row["created_at"])
                if created_at is None:
                    self.stderr.write(
                        self.style.WARNING(
                            f"spelling_corrections id={row_id}: unparseable created_at "
                            f"{row['created_at']!r} — using epoch"
                        )
                    )
                    created_at = datetime(1970, 1, 1)

                anchor_id = row["anchor_id"]
                anchor = Anchor.objects.filter(id=anchor_id).first()
                if anchor is None:
                    counts["skipped"] += 1
                    self.stderr.write(
                        self.style.WARNING(
                            f"spelling_corrections id={row_id}: anchor_id={anchor_id} "
                            "not found — skipping row"
                        )
                    )
                    continue

                youtube_id = row["youtube_id"] or ""
                transcript = None
                if youtube_id:
                    transcript = Transcript.objects.filter(youtube_id=youtube_id).first()
                    if transcript is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"spelling_corrections id={row_id}: youtube_id={youtube_id!r} "
                                "not found on transcript — setting NULL"
                            )
                        )

                defaults = {
                    "transcript": transcript,
                    "run_id": row["run_id"] or "",
                    "anchor": anchor,
                    "target_kind": row["target_kind"] or "factual_anchor",
                    "original_term": row["original_term"] or "",
                    "corrected_term": row["corrected_term"] or "",
                    "audit_note": row["audit_note"] or "",
                    "extractor_name": row["extractor_name"] or "",
                    "model": row["model"] or "",
                    "created_at": created_at,
                }
                if dry_run:
                    counts["created"] += 1
                    continue

                _, created = SpellingCorrection.objects.update_or_create(
                    id=row_id, defaults=defaults
                )
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"spelling_corrections id={row['id']}: {exc}")
                if not skip_errors:
                    raise

        return counts

    def _import_art(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        rows = conn.execute("SELECT * FROM art ORDER BY id").fetchall()
        self.stdout.write(f"Found {len(rows)} art row(s)")

        for row in rows:
            try:
                row_id = row["id"]
                transcript = None
                transcript_id = row["transcript_id"]
                if transcript_id is not None:
                    transcript = Transcript.objects.filter(id=transcript_id).first()
                    if transcript is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"art id={row_id}: transcript_id={transcript_id} "
                                "not found — setting NULL"
                            )
                        )

                article = None
                article_id = row["article_id"]
                if article_id is not None:
                    article = Article.objects.filter(id=article_id).first()
                    if article is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"art id={row_id}: article_id={article_id} "
                                "not found — setting NULL"
                            )
                        )

                image_data = row["image_data"]
                if image_data is not None and not isinstance(image_data, bytes):
                    image_data = bytes(image_data)

                defaults = {
                    "artist_name": row["artist_name"] or "",
                    "title": row["title"] or "",
                    "prompt": row["prompt"] or "",
                    "medium": row["medium"] or "",
                    "aesthetic": row["aesthetic"] or "",
                    "image_url": row["image_url"] or "",
                    "image_data": image_data,
                    "snippet": row["snippet"] or "",
                    "model": row["model"] or "",
                    "transcript": transcript,
                    "article": article,
                    "created_at": parse_datetime(row["created_date"]),
                }
                if dry_run:
                    counts["created"] += 1
                    continue

                _, created = Art.objects.update_or_create(id=row_id, defaults=defaults)
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"art id={row['id']}: {exc}")
                if not skip_errors:
                    raise

        return counts

    def _import_reference_rows(
        self,
        conn: sqlite3.Connection,
        *,
        table: str,
        model,
        field_map: dict[str, str],
        dry_run: bool,
        skip_errors: bool,
    ) -> dict[str, int]:
        """Generic importer for small lookup tables (journalists, tones, categories).

        Args:
            conn: Open read-only SQLite connection.
            table: SQLite table name to ``SELECT * FROM``.
            model: Django model class (must support ``objects.update_or_create``).
            field_map: Maps SQLite column names to Django field names. Columns
                mapped to ``created_at`` are parsed as datetimes; other ``None``
                values become empty strings.
            dry_run: Count rows without writing.
            skip_errors: Log and continue on row failure instead of aborting.

        Returns:
            Per-table counts dict (``created``, ``updated``, ``skipped``, ``errors``).
        """
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        rows = conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
        self.stdout.write(f"Found {len(rows)} {table} row(s)")

        for row in rows:
            try:
                row_id = row["id"]
                defaults = {}
                for sqlite_col, model_field in field_map.items():
                    value = row[sqlite_col]
                    if model_field == "created_at":
                        defaults[model_field] = parse_datetime(value)
                    elif value is None:
                        defaults[model_field] = "" if model_field != "created_at" else None
                    else:
                        defaults[model_field] = value

                if dry_run:
                    counts["created"] += 1
                    continue

                _, created = model.objects.update_or_create(id=row_id, defaults=defaults)
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"{table} id={row['id']}: {exc}")
                if not skip_errors:
                    raise

        return counts

    def _import_journalists(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        """Import SQLite ``journalists`` into ``Journalist``.

        Column rename: SQLite ``articles`` → Django ``articles_text`` (bio field,
        not a relation).
        """
        return self._import_reference_rows(
            conn,
            table="journalists",
            model=Journalist,
            field_map={
                "full_name": "full_name",
                "first_name": "first_name",
                "last_name": "last_name",
                "bio": "bio",
                "articles": "articles_text",
                "description": "description",
                "created_date": "created_at",
            },
            dry_run=dry_run,
            skip_errors=skip_errors,
        )

    def _import_tones(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        """Import SQLite ``tones`` into ``Tone``."""
        return self._import_reference_rows(
            conn,
            table="tones",
            model=Tone,
            field_map={"name": "name", "created_date": "created_at"},
            dry_run=dry_run,
            skip_errors=skip_errors,
        )

    def _import_article_types(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        """Import SQLite ``categories`` into ``ArticleType``.

        The SQLite table is still named ``categories``; Django renamed the model
        to ``ArticleType`` to avoid confusion with committee/event categories.
        """
        return self._import_reference_rows(
            conn,
            table="categories",
            model=ArticleType,
            field_map={"name": "name", "created_date": "created_at"},
            dry_run=dry_run,
            skip_errors=skip_errors,
        )

    def _import_articles(
        self, conn: sqlite3.Connection, *, dry_run: bool, skip_errors: bool
    ) -> dict[str, int]:
        """Import SQLite ``articles`` into ``Article``.

        Resolves ``transcript_id`` and ``journalist_id`` to FK objects already
        in Postgres. Missing targets log a warning and store ``NULL``. Column
        rename: SQLite ``date`` → Django ``published_at``. ``spell_checked`` is
        coerced to bool (defaults to ``False`` when null). Slugs are always
        rebuilt via :func:`make_article_slug`.
        """
        counts = {"created": 0, "updated": 0, "skipped": 0, "errors": 0}
        rows = conn.execute("SELECT * FROM articles ORDER BY id").fetchall()
        self.stdout.write(f"Found {len(rows)} article row(s)")

        for row in rows:
            try:
                row_id = row["id"]
                title = row["title"] or ""
                transcript_id = row["transcript_id"]
                transcript = None
                if transcript_id is not None:
                    transcript = Transcript.objects.filter(id=transcript_id).first()
                    if transcript is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"article id={row_id}: transcript_id={transcript_id} "
                                "not found — setting NULL"
                            )
                        )

                journalist = None
                journalist_id = row["journalist_id"]
                if journalist_id is not None:
                    journalist = Journalist.objects.filter(id=journalist_id).first()
                    if journalist is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"article id={row_id}: journalist_id={journalist_id} "
                                "not found — setting NULL"
                            )
                        )

                tone = None
                tone_name = (row["tone"] or "").strip()
                if tone_name:
                    tone = Tone.objects.filter(name=tone_name).first()
                    if tone is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"article id={row_id}: tone={tone_name!r} "
                                "not found — setting NULL"
                            )
                        )

                article_type = None
                type_name = (row["article_type"] or "").strip()
                if type_name:
                    article_type = ArticleType.objects.filter(name=type_name).first()
                    if article_type is None:
                        self.stderr.write(
                            self.style.WARNING(
                                f"article id={row_id}: article_type={type_name!r} "
                                "not found — setting NULL"
                            )
                        )

                spell_checked = row["spell_checked"]
                if spell_checked is None:
                    spell_checked_bool = False
                else:
                    spell_checked_bool = bool(spell_checked)

                defaults = {
                    "category": resolve_category(row["committee"] or ""),
                    "youtube_id": (
                        (transcript.youtube_id if transcript and transcript.youtube_id else None)
                        or ((row["youtube_id"] or "").strip() or None)
                    ),
                    "journalist": journalist,
                    "title": title,
                    "content": row["content"] or "",
                    "transcript": transcript,
                    "published_at": parse_datetime(row["date"]),
                    "tone": tone,
                    "article_type": article_type,
                    "bullet_points": row["bullet_points"] or "",
                    "view_count": row["view_count"],
                    "spell_checked": spell_checked_bool,
                    "slug": make_article_slug(title, row_id),
                }

                if dry_run:
                    counts["created"] += 1
                    continue

                _, created = Article.objects.update_or_create(
                    id=row_id, defaults=defaults
                )
                if created:
                    counts["created"] += 1
                else:
                    counts["updated"] += 1
            except Exception as exc:
                counts["errors"] += 1
                self.stderr.write(f"article id={row['id']}: {exc}")
                if not skip_errors:
                    raise

        return counts
