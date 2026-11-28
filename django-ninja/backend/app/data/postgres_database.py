"""Postgres-backed stand-in for :class:`app.data.create_database.Database`.

Uses Django ORM + a thin cursor adapter so existing FastAPI managers/routers
keep working while the pipeline writes to the same Postgres as django-ninja.

Activate with ``APP_DB=postgres`` (see :func:`open_app_database`).
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Any, List, Optional, Tuple, Union

from django.db import connection
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from api.models import (
    Art,
    Article,
    ArticleType,
    Category,
    Committee,
    Journalist,
    Tone,
    Transcript,
    VideoQueue,
)
from api.models.article import make_article_slug
from api.models.category import category_name, resolve_category

logger = logging.getLogger(__name__)


def _parse_dt(value: Any):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if timezone.is_naive(value):
            return timezone.make_aware(value, timezone.get_current_timezone())
        return value
    if isinstance(value, str):
        parsed = parse_datetime(value.replace("Z", "+00:00"))
        if parsed is None:
            try:
                parsed = datetime.fromisoformat(value)
            except ValueError:
                return None
        if timezone.is_naive(parsed):
            return timezone.make_aware(parsed, timezone.get_current_timezone())
        return parsed
    return None


def _article_slug(title: str, article_id: int) -> str:
    """Match import command: slugify(title)-{id}."""
    return make_article_slug(title)


def _serialize_article(article: Article) -> dict:
    return {
        "id": article.id,
        "committee": category_name(article),
        "category": category_name(article),
        "youtube_id": article.youtube_id or "",
        "journalist_id": article.journalist_id,
        "title": article.title or "",
        "content": article.content or "",
        "transcript_id": article.transcript_id,
        "date": article.published_at.isoformat() if article.published_at else "",
        "tone": article.tone.name if article.tone_id else None,
        "article_type": article.article_type.name if article.article_type_id else None,
        "bullet_points": article.bullet_points or "",
        "view_count": article.view_count,
        "spell_checked": bool(article.spell_checked),
    }


def _transcript_tuple(t: Transcript) -> Tuple:
    """SQLite ``SELECT *`` column order used by callers."""
    return (
        t.id,
        category_name(t),
        t.youtube_id or "",
        t.content or "",
        t.meeting_date or "",
        t.yt_published_date.isoformat() if t.yt_published_date else None,
        t.fetch_date.isoformat() if t.fetch_date else None,
        t.model or "",
        t.video_title or "",
        t.video_duration_seconds,
        t.video_duration_formatted or "",
        t.video_channel or "",
        t.view_count,
        t.like_count,
        t.comment_count,
    )


def _resolve_tone_id(tone_name: Optional[str]) -> Optional[int]:
    if not tone_name:
        return None
    row = Tone.objects.filter(name=tone_name).only("id").first()
    return row.id if row else None


def _resolve_article_type_id(type_name: Optional[str]) -> Optional[int]:
    if not type_name:
        return None
    row = ArticleType.objects.filter(name=type_name).only("id").first()
    return row.id if row else None


# Django BooleanField columns written as 0/1 in legacy SQLite SQL
_BOOL_COLUMNS = frozenset(
    {
        "transcript_available",
        "spell_checked",
        "has_official_vote",
        "has_official_roll_call",
        "has_voting_roll_call",
        "has_attendance_roll_call",
    }
)


class _PostgresCursor:
    """Minimal sqlite3-cursor lookalike over Django's Postgres connection."""

    def __init__(self) -> None:
        self._cursor = None
        self.lastrowid: Optional[int] = None
        self.rowcount: int = -1
        self._pending_rows: Optional[list] = None

    @staticmethod
    def _sqlite_catalog_result(sql: str) -> Optional[list]:
        """SQLite ``sqlite_master`` probes — tables already exist on Postgres."""
        if not re.search(r"\bsqlite_(?:temp_)?master\b", sql, re.I):
            return None
        name_match = re.search(r"name\s*=\s*['\"](\w+)['\"]", sql, re.I)
        if name_match:
            return [(name_match.group(1),)]
        return [("transcripts",)]

    @staticmethod
    def _cursor_unusable(cur) -> bool:
        if cur is None:
            return True
        if getattr(cur, "closed", False):
            return True
        inner = getattr(cur, "cursor", None)
        return bool(inner is not None and getattr(inner, "closed", False))

    def _drop_cursor(self) -> None:
        cur = self._cursor
        self._cursor = None
        if cur is None:
            return
        try:
            cur.close()
        except Exception:
            pass

    def _ensure(self):
        # Runtime holds one PostgresDatabase for the process. Django closes the
        # connection after awaits / request boundaries; never reuse a dead cursor.
        connection.ensure_connection()
        if self._cursor_unusable(self._cursor):
            self._cursor = connection.cursor()
        return self._cursor

    def _rewrite(self, sql: str) -> tuple[str, bool]:
        """
        Translate SQLite-flavored SQL → Postgres.

        Returns ``(rewritten_sql, insert_or_ignore)``.
        """
        insert_or_ignore = bool(re.search(r"\bINSERT\s+OR\s+IGNORE\b", sql, re.I))
        rewritten = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", sql, flags=re.I)
        rewritten = rewritten.replace("?", "%s")

        # SQLite column names → Postgres / Django columns
        rewritten = re.sub(r"\bcreated_date\b", "created_at", rewritten)
        # articles.date → published_at (word-boundary; avoid matching *_date)
        rewritten = re.sub(
            r"(?<!\w)date(?!\w)",
            "published_at",
            rewritten,
            flags=re.IGNORECASE,
        )

        # SQLite 0/1 booleans → Postgres TRUE/FALSE literals
        for col in _BOOL_COLUMNS:
            rewritten = re.sub(
                rf"\b{col}\s*=\s*0\b",
                f"{col} = FALSE",
                rewritten,
                flags=re.I,
            )
            rewritten = re.sub(
                rf"\b{col}\s*=\s*1\b",
                f"{col} = TRUE",
                rewritten,
                flags=re.I,
            )

        # Prefer name lookups for legacy tone/article_type text columns on articles
        if re.search(r"\bFROM\s+articles\b", rewritten, re.I) and re.search(
            r"\btone\b", rewritten, re.I
        ):
            rewritten = re.sub(
                r"(?<!\.)\btone\b(?!\s*_id)",
                "(SELECT name FROM tones WHERE tones.id = articles.tone_id)",
                rewritten,
                flags=re.I,
            )
        if re.search(r"\bFROM\s+articles\b", rewritten, re.I) and re.search(
            r"\barticle_type\b", rewritten, re.I
        ):
            rewritten = re.sub(
                r"(?<!\.)\barticle_type\b(?!\s*_id)",
                "(SELECT name FROM categories WHERE categories.id = articles.article_type_id)",
                rewritten,
                flags=re.I,
            )

        # Legacy committee text → content_categories FK (writes) or name (reads)
        rewritten = self._rewrite_committee_sql(rewritten)
        return rewritten, insert_or_ignore

    @staticmethod
    def _rewrite_committee_sql(sql: str) -> str:
        """Map SQLite ``committee`` text columns onto ``category_id`` / name."""

        def _insert_cols(match: re.Match) -> str:
            table, cols = match.group(1), match.group(2)
            cols = re.sub(r"\bcommittee\b", "category_id", cols, flags=re.I)
            return f"INSERT INTO {table} ({cols})"

        sql = re.sub(
            r"INSERT\s+INTO\s+(transcripts|articles)\s*\(([^)]+)\)",
            _insert_cols,
            sql,
            flags=re.I,
        )
        sql = re.sub(
            r"\b(UPDATE\s+(?:transcripts|articles)\s+SET\s+(?:[^=]+=(?:%s|\?)\s*,\s*)*)committee\s*=",
            r"\1category_id =",
            sql,
            flags=re.I,
        )
        sql = re.sub(
            r"\b(\w+)\.committee\b",
            r"(SELECT name FROM content_categories WHERE content_categories.id = \1.category_id)",
            sql,
            flags=re.I,
        )
        if re.search(r"\bFROM\s+transcripts\b", sql, re.I) and re.search(
            r"(?<!\.)\bcommittee\b", sql, re.I
        ):
            sql = re.sub(
                r"(?<!\.)\bcommittee\b(?!\s*_id)",
                "(SELECT name FROM content_categories WHERE content_categories.id = transcripts.category_id)",
                sql,
                flags=re.I,
            )
        elif re.search(r"\bFROM\s+articles\b", sql, re.I) and re.search(
            r"(?<!\.)\bcommittee\b", sql, re.I
        ):
            sql = re.sub(
                r"(?<!\.)\bcommittee\b(?!\s*_id)",
                "(SELECT name FROM content_categories WHERE content_categories.id = articles.category_id)",
                sql,
                flags=re.I,
            )
        return sql

    def _resolve_committee_params(self, original_sql: str, params: Any) -> tuple:
        """Turn committee name strings into ``content_categories.id`` for writes."""
        if not params:
            return ()
        params_list = list(params)
        indices: list[int] = []
        insert = re.search(
            r"INSERT\s+INTO\s+(\w+)\s*\(([^)]+)\)", original_sql, flags=re.I
        )
        if insert and insert.group(1).lower() in ("transcripts", "articles"):
            cols = [c.strip().lower() for c in insert.group(2).split(",")]
            if "committee" in cols:
                indices.append(cols.index("committee"))
        update = re.search(
            r"UPDATE\s+(\w+)\s+SET\s+(.*?)(?:\s+WHERE|\s*$)",
            original_sql,
            flags=re.I | re.S,
        )
        if update and update.group(1).lower() in ("transcripts", "articles"):
            param_i = 0
            for assignment in update.group(2).split(","):
                placeholders = assignment.count("?") + assignment.count("%s")
                if re.match(r"\s*committee\s*=", assignment, flags=re.I):
                    indices.append(param_i)
                param_i += placeholders
        for i in indices:
            if i < len(params_list) and not isinstance(params_list[i], int):
                params_list[i] = resolve_category(params_list[i]).pk
        return tuple(params_list)

    def _coerce_bool_params(self, sql: str, params: Any) -> tuple:
        """Turn 0/1 ints into bools for known boolean columns in INSERT/UPDATE."""
        if not params:
            return ()
        params_list = list(params)

        insert_cols = re.search(
            r"INSERT\s+INTO\s+\w+\s*\(([^)]+)\)", sql, flags=re.I
        )
        if insert_cols:
            cols = [c.strip().lower() for c in insert_cols.group(1).split(",")]
            for i, col in enumerate(cols):
                if (
                    col in _BOOL_COLUMNS
                    and i < len(params_list)
                    and params_list[i] in (0, 1)
                ):
                    params_list[i] = bool(params_list[i])
            return tuple(params_list)

        # UPDATE … SET bool_col = %s
        for col in _BOOL_COLUMNS:
            if re.search(rf"\b{col}\s*=\s*%s\b", sql, flags=re.I):
                for i, value in enumerate(params_list):
                    if value in (0, 1):
                        # Only coerce the first 0/1 that pairs with a bool SET;
                        # remaining ints (ids) stay as-is after first match cycle.
                        params_list[i] = bool(value)
                        break
        return tuple(params_list)

    def _inject_anchor_defaults(self, sql: str) -> str:
        """
        SQLite left omitted columns at DEFAULT 0 / ''.

        Postgres anchors columns are NOT NULL without server defaults, so raw
        INSERTs from AnchorManager must supply them.
        """
        match = re.search(
            r"INSERT\s+INTO\s+anchors\s*\(([^)]+)\)\s*VALUES\s*\(([^)]+)\)",
            sql,
            flags=re.I,
        )
        if not match:
            return sql
        cols = [c.strip() for c in match.group(1).split(",")]
        vals = [v.strip() for v in match.group(2).split(",")]
        if len(cols) != len(vals):
            return sql
        present = {c.lower() for c in cols}
        for col, default_sql in (
            ("has_official_roll_call", "FALSE"),
            ("has_voting_roll_call", "FALSE"),
            ("has_attendance_roll_call", "FALSE"),
            ("embedding_id", "''"),
            ("embedding_model", "''"),
        ):
            if col not in present:
                cols.append(col)
                vals.append(default_sql)
        return (
            f"INSERT INTO anchors ({', '.join(cols)}) VALUES ({', '.join(vals)})"
            + sql[match.end() :]
        )

    # NOT NULL text columns per table: SQLite NULL → Postgres "".
    # Do not list nullable ints (e.g. anchors.timestamp_seconds).
    _NONE_TO_EMPTY_BY_TABLE: dict[str, frozenset[str]] = {
        "anchors": frozenset(
            {
                "run_id",
                "doc_type",
                "timestamp_string",
                "anchor_headline",
                "anchor_text",
                "roll_call_type",
                "fact_check_note",
                "text_to_embed",
                "extractor_name",
                "model",
                "embedding_id",
                "embedding_model",
            }
        ),
        "spelling_corrections": frozenset(
            {
                "run_id",
                "target_kind",
                "original_term",
                "corrected_term",
                "audit_note",
                "extractor_name",
                "model",
            }
        ),
        "fact_check_removals": frozenset(
            {
                "run_id",
                "kind",
                "original_timestamp_string",
                "original_anchor_headline",
                "original_anchor_text",
                "audit_note",
                "extractor_name",
                "model",
            }
        ),
    }

    def _coerce_not_null_text(self, sql: str, params: tuple) -> tuple:
        match = re.search(
            r"INSERT\s+INTO\s+(\w+)\s*\(([^)]+)\)", sql, flags=re.I
        )
        if not match or not params:
            return params
        table = match.group(1).lower()
        none_to_empty = self._NONE_TO_EMPTY_BY_TABLE.get(table)
        if not none_to_empty:
            return params
        cols = [c.strip().lower() for c in match.group(2).split(",")]
        out = list(params)
        for i, col in enumerate(cols):
            if i < len(out) and out[i] is None and col in none_to_empty:
                out[i] = ""
        return tuple(out)

    def execute(self, sql: str, params: Any = None):
        catalog = self._sqlite_catalog_result(sql)
        if catalog is not None:
            self._pending_rows = list(catalog)
            self.rowcount = len(catalog)
            self.lastrowid = None
            return self

        if params:
            params = self._resolve_committee_params(sql, params)
        rewritten, insert_or_ignore = self._rewrite(sql)
        rewritten = self._inject_anchor_defaults(rewritten)
        params = self._coerce_bool_params(rewritten, params)
        if params:
            params = self._coerce_not_null_text(rewritten, params)

        self._pending_rows = None
        cur = self._ensure()
        is_insert = bool(re.match(r"\s*INSERT\b", rewritten, re.I))
        try:
            if is_insert and "RETURNING" not in rewritten.upper():
                suffix = ""
                if insert_or_ignore:
                    suffix += " ON CONFLICT DO NOTHING"
                suffix += " RETURNING id"
                rewritten = rewritten.rstrip().rstrip(";") + suffix
                cur.execute(rewritten, params)
                row = cur.fetchone()
                self.lastrowid = int(row[0]) if row else None
                self.rowcount = 1 if row else 0
                return self

            cur.execute(rewritten, params)
            self.rowcount = cur.rowcount
            return self
        except Exception:
            self._drop_cursor()
            try:
                connection.rollback()
            except Exception:
                pass
            raise

    @staticmethod
    def _sqlite_friendly(value: Any) -> Any:
        """Match SQLite text dates: return ISO strings for datetime/date values."""
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        return value

    def fetchone(self):
        if self._pending_rows is not None:
            if not self._pending_rows:
                return None
            return tuple(self._pending_rows.pop(0))
        row = self._ensure().fetchone()
        if row is None:
            return None
        return tuple(self._sqlite_friendly(v) for v in row)

    def fetchall(self):
        if self._pending_rows is not None:
            rows = [tuple(r) for r in self._pending_rows]
            self._pending_rows = []
            return rows
        rows = self._ensure().fetchall()
        return [tuple(self._sqlite_friendly(v) for v in row) for row in rows]

    def close(self) -> None:
        self._pending_rows = None
        self._drop_cursor()


class _PostgresConnection:
    def __init__(self, owner: "PostgresDatabase") -> None:
        self._owner = owner

    def execute(self, sql: str, params: Any = None):
        cur = _PostgresCursor()
        cur.execute(sql, params)
        return cur

    def commit(self) -> None:
        # Django autocommit is on by default; no-op when already committed.
        if not connection.get_autocommit():
            connection.commit()

    def rollback(self) -> None:
        connection.rollback()

    def close(self) -> None:
        # SQLite closes the file handle. Django's connection is process-wide
        # (one PostgresDatabase lives on get_runtime()) — do not kill it.
        self._owner.cursor.close()


class PostgresDatabase:
    """Drop-in replacement for :class:`Database` backed by Django/Postgres."""

    def __init__(self) -> None:
        self.logger = logging.getLogger("Database_postgres")
        self.db_path = "postgres://django-ninja-db/django_mirror"
        self.conn = _PostgresConnection(self)
        self.cursor = _PostgresCursor()
        self.is_connected = False
        self.tables_created = True
        self._connect()

    def _connect(self) -> None:
        connection.ensure_connection()
        self.is_connected = True
        self._resync_id_sequences()
        self.logger.info("Connected to Postgres via Django ORM")

    def _resync_id_sequences(self) -> None:
        """Keep IDENTITY sequences ahead of max(id) after PK-preserving imports."""
        tables = (
            "transcripts",
            "articles",
            "anchors",
            "art",
            "video_queue",
            "journalists",
            "tones",
            "categories",
            "content_categories",
            "fact_check_removals",
            "spelling_corrections",
        )
        with connection.cursor() as cur:
            for table in tables:
                # table names are a fixed allowlist (not user input)
                cur.execute(
                    f"""
                    SELECT setval(
                        pg_get_serial_sequence('{table}', 'id'),
                        COALESCE((SELECT MAX(id) FROM {table}), 1),
                        true
                    )
                    """
                )

    def _log_operation(self, operation: str, details: dict = None) -> None:
        self.logger.debug("%s %s", operation, details or {})

    def _log_error(
        self, operation: str, error: Exception, details: dict = None
    ) -> None:
        self.logger.error("%s failed: %s | %s", operation, error, details or {})

    # --- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        self.cursor.close()
        self.is_connected = False

    def reconnect(self) -> None:
        self.cursor.close()
        connection.close()
        self.cursor = _PostgresCursor()
        self._connect()

    def get_database_state(self) -> dict:
        return {
            "backend": "postgres",
            "connected": self.is_connected,
            "transcripts": Transcript.objects.count(),
            "articles": Article.objects.count(),
        }

    def log_database_state(self) -> None:
        self.logger.info("DB state: %s", self.get_database_state())

    def check_database_health(self) -> dict:
        try:
            connection.ensure_connection()
            return {"healthy": True, "backend": "postgres"}
        except Exception as e:
            return {"healthy": False, "error": str(e)}

    def test_write_permissions(self) -> bool:
        return self.is_connected

    # --- transcripts -------------------------------------------------------

    def add_transcript(
        self,
        committee: str,
        title: str,
        content: str,
        date: str,
        ArticleType: str,
        video_title: str,
        video_duration_seconds: int,
        video_duration_formatted: str,
        video_channel: str,
        video_description: str,
        youtube_id: str,
        fetch_date: str,
        model: str,
        view_count: int,
        like_count: int,
        comment_count: int,
    ) -> None:
        # video_description / title / ArticleType are SQLite-era args; PG schema
        # stores meeting identity on meeting_date + video_title.
        _ = (title, ArticleType, video_description)
        obj, _created = Transcript.objects.update_or_create(
            youtube_id=youtube_id,
            defaults={
                "category": resolve_category(committee),
                "content": content or "",
                "meeting_date": "",
                "yt_published_date": _parse_dt(date),
                "fetch_date": _parse_dt(fetch_date) or timezone.now(),
                "model": model or "",
                "video_title": video_title or "",
                "video_duration_seconds": video_duration_seconds,
                "video_duration_formatted": video_duration_formatted or "",
                "video_channel": video_channel or "",
                "view_count": view_count,
                "like_count": like_count,
                "comment_count": comment_count,
            },
        )
        self.cursor.lastrowid = obj.id
        self.logger.info("Upserted transcript id=%s youtube_id=%s", obj.id, youtube_id)

    def get_transcripts(self) -> List[Tuple[Union[int, str]]]:
        return [_transcript_tuple(t) for t in Transcript.objects.select_related("category").order_by("id")]

    def transcript_exists_by_youtube_id(self, youtube_id: str) -> bool:
        return Transcript.objects.filter(youtube_id=youtube_id).exists()

    def get_transcript_by_youtube_id(
        self, youtube_id: str
    ) -> Optional[Tuple[Union[int, str]]]:
        t = Transcript.objects.select_related("category").filter(youtube_id=youtube_id).first()
        return _transcript_tuple(t) if t else None

    def get_transcript_by_id(self, transcript_id: int) -> Optional[Tuple]:
        t = Transcript.objects.select_related("category").filter(id=transcript_id).first()
        return _transcript_tuple(t) if t else None

    def delete_transcript_by_id(self, transcript_id: int) -> bool:
        deleted, _ = Transcript.objects.filter(id=transcript_id).delete()
        return deleted > 0

    def update_transcript_committee(self, youtube_id: str, committee: str) -> bool:
        return bool(
            Transcript.objects.filter(youtube_id=youtube_id).update(
                category_id=resolve_category(committee).pk
            )
        )

    # --- journalists / committees ------------------------------------------

    def add_journalist(
        self,
        first_name: str,
        last_name: str,
        bio: Optional[str] = None,
        articles: Optional[str] = None,
        description: Optional[str] = None,
        full_name: Optional[str] = None,
    ) -> int:
        name = full_name or f"{first_name} {last_name}".strip()
        obj, _ = Journalist.objects.update_or_create(
            full_name=name,
            defaults={
                "first_name": first_name or "",
                "last_name": last_name or "",
                "bio": bio or "",
                "articles_text": articles or "",
                "description": description or "",
                "created_at": timezone.now(),
            },
        )
        return obj.id

    def add_committee(
        self, name: str, description: Optional[str], created_date: Optional[str]
    ) -> None:
        _ = description  # SQLite had description; Postgres Committee is name-only
        Committee.objects.get_or_create(
            name=name,
            defaults={"created_at": _parse_dt(created_date) or timezone.now()},
        )

    # --- articles ----------------------------------------------------------

    def add_article(
        self,
        committee: str,
        youtube_id: str,
        journalist_id: int,
        content: str,
        transcript_id: int,
        date: str,
        article_type: Optional[str],
        tone: Optional[str] = None,
        title: Optional[str] = None,
    ) -> int:
        view_count = None
        tr = Transcript.objects.filter(youtube_id=youtube_id).only("view_count", "youtube_id").first()
        if tr is None and transcript_id:
            tr = Transcript.objects.filter(id=transcript_id).only("view_count", "youtube_id").first()
        if tr:
            view_count = tr.view_count

        # Temporary unique slug, then rewrite with id suffix after insert
        temp_slug = f"pending-{youtube_id}-{timezone.now().timestamp()}"
        article_youtube_id = (tr.youtube_id if tr and tr.youtube_id else None) or (
            (youtube_id or "").strip() or None
        )
        article = Article(
            category=resolve_category(committee),
            youtube_id=article_youtube_id,
            journalist_id=journalist_id,
            title=title or "",
            content=content or "",
            transcript_id=transcript_id,
            published_at=_parse_dt(date) or timezone.now(),
            tone_id=_resolve_tone_id(tone),
            article_type_id=_resolve_article_type_id(article_type),
            view_count=view_count,
            slug=temp_slug[:255],
        )
        article.save()
        article.slug = _article_slug(article.title, article.id)
        article.save(update_fields=["slug"])
        self.logger.info("Added article id=%s", article.id)
        return article.id

    def get_article_by_id(self, article_id: int) -> Optional[dict]:
        article = (
            Article.objects.select_related("tone", "article_type", "category")
            .filter(id=article_id)
            .first()
        )
        return _serialize_article(article) if article else None

    def get_article_by_youtube_id(self, youtube_id: str) -> Optional[dict]:
        article = (
            Article.objects.select_related("tone", "article_type", "category")
            .filter(youtube_id=youtube_id)
            .order_by("-id")
            .first()
        )
        return _serialize_article(article) if article else None

    def get_all_articles(self) -> List[dict]:
        qs = Article.objects.select_related("tone", "article_type", "category").order_by("id")
        return [_serialize_article(a) for a in qs]

    def update_article_bullet_points(self, article_id: int, bullet_points: str) -> bool:
        return bool(
            Article.objects.filter(id=article_id).update(
                bullet_points=bullet_points or ""
            )
        )

    def update_article_content(self, article_id: int, content: str) -> bool:
        return bool(Article.objects.filter(id=article_id).update(content=content or ""))

    def update_article_committee(self, youtube_id: str, committee: str) -> bool:
        return bool(
            Article.objects.filter(youtube_id=youtube_id).update(
                category_id=resolve_category(committee).pk
            )
        )

    def update_article_title(self, article_id: int, title: str) -> bool:
        article = Article.objects.filter(id=article_id).first()
        if not article:
            return False
        article.title = title or ""
        article.slug = _article_slug(article.title, article.id)
        article.save(update_fields=["title", "slug"])
        return True

    def delete_article_by_id(self, article_id: int) -> bool:
        deleted, _ = Article.objects.filter(id=article_id).delete()
        return deleted > 0

    # --- art ---------------------------------------------------------------

    def add_art(
        self,
        prompt: str,
        image_url: str,
        image_data: bytes,
        medium: Optional[str] = None,
        aesthetic: Optional[str] = None,
        title: Optional[str] = None,
        artist_name: Optional[str] = None,
        snippet: Optional[str] = None,
        transcript_id: Optional[int] = None,
        article_id: Optional[int] = None,
        model: Optional[str] = None,
    ) -> int:
        art = Art.objects.create(
            artist_name=artist_name or "",
            title=title or "",
            prompt=prompt or "",
            medium=medium or "",
            aesthetic=aesthetic or "",
            image_url=image_url or "",
            image_data=image_data,
            snippet=snippet or "",
            model=model or "",
            transcript_id=transcript_id,
            article_id=article_id,
            created_at=timezone.now(),
        )
        return art.id

    def get_art_by_article_id(self, article_id: int) -> Optional[dict]:
        art = Art.objects.filter(article_id=article_id).order_by("-id").first()
        if not art:
            return None
        return {
            "id": art.id,
            "image_data": bytes(art.image_data) if art.image_data else None,
            "image_url": art.image_url,
            "article_id": art.article_id,
        }

    def get_art_by_id(self, art_id: int) -> Optional[dict]:
        art = Art.objects.filter(id=art_id).first()
        if not art:
            return None
        return {
            "id": art.id,
            "artist_name": art.artist_name,
            "title": art.title,
            "prompt": art.prompt,
            "medium": art.medium,
            "aesthetic": art.aesthetic,
            "image_data": bytes(art.image_data) if art.image_data else None,
            "snippet": art.snippet,
            "transcript_id": art.transcript_id,
            "article_id": art.article_id,
            "created_date": art.created_at.isoformat() if art.created_at else None,
            "model": art.model,
        }

    def get_featured_image_by_youtube_id(self, youtube_id: str) -> Optional[tuple]:
        article = Article.objects.filter(youtube_id=youtube_id).order_by("-id").first()
        if not article:
            return None
        art = Art.objects.filter(article_id=article.id).order_by("-id").first()
        if not art or not art.image_data:
            return None
        return (art.id, bytes(art.image_data))

    def delete_art_by_article_id(self, article_id: int) -> int:
        deleted, _ = Art.objects.filter(article_id=article_id).delete()
        return deleted

    def delete_art_by_id(self, art_id: int) -> bool:
        deleted, _ = Art.objects.filter(id=art_id).delete()
        return deleted > 0

    def delete_all_art(self) -> int:
        count = Art.objects.count()
        Art.objects.all().delete()
        return count

    def update_art_image(
        self,
        art_id: int,
        prompt: str,
        image_data: bytes,
        medium: Optional[str] = None,
        aesthetic: Optional[str] = None,
        model: Optional[str] = None,
    ) -> bool:
        from django.utils import timezone
        
        updates = {
            "prompt": prompt or "",
            "image_data": image_data,
            "updated_at": timezone.now(),  # Explicit: QuerySet.update bypasses auto_now
        }
        if medium is not None:
            updates["medium"] = medium
        if aesthetic is not None:
            updates["aesthetic"] = aesthetic
        if model is not None:
            updates["model"] = model
        return bool(Art.objects.filter(id=art_id).update(**updates))
