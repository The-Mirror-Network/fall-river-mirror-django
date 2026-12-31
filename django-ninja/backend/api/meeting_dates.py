"""Parse MM-DD-YYYY meeting_date text for SQL filters."""

from datetime import date
import re

from django.db.models import Case, DateField, F, Func, Value, When

MEETING_DATE_RE = r"^\d{1,2}-\d{1,2}-\d{4}$"
ISO_MEETING_DATE_RE = r"^\d{4}-\d{2}-\d{2}$"
_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_PROSE_DATE_RE = re.compile(
    r"\b("
    r"January|February|March|April|May|June|July|August|September|October|November|December"
    r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(\d{4}))?\b",
    re.IGNORECASE,
)


class ToDate(Func):
    """Parse ``M(M)-D(D)-YYYY`` meeting-date text into a date.

    Postgres keeps ``to_date(text, format)``. SQLite rewrites the same
    shape with ``substr`` / ``instr`` / ``printf`` / ``date(...)`` and
    ignores the format argument (the only caller uses ``MM-DD-YYYY``).
    """

    function = "to_date"
    arity = 2
    output_field = DateField()

    def as_sqlite(self, compiler, connection, **extra_context):
        lhs, lhs_params = compiler.compile(self.source_expressions[0])
        # Ignore format (source_expressions[1]); only M(M)-D(D)-YYYY is used.
        rest = f"substr({lhs}, instr({lhs}, '-') + 1)"
        # Escape % as %% so Django's SQL param formatting leaves printf codes intact.
        # Parens: date( printf( ... ) ) — three closers after the last CAST.
        sql = (
            "date(printf('%%04d-%%02d-%%02d', "
            f"CAST(substr({rest}, instr({rest}, '-') + 1) AS INTEGER), "
            f"CAST(substr({lhs}, 1, instr({lhs}, '-') - 1) AS INTEGER), "
            f"CAST(substr({rest}, 1, instr({rest}, '-') - 1) AS INTEGER)))"
        )
        occurrences = 0
        start = 0
        while True:
            idx = sql.find(lhs, start)
            if idx < 0:
                break
            occurrences += 1
            start = idx + len(lhs)
        return sql, tuple(lhs_params) * occurrences if lhs_params else ()


def meeting_date_annotation(field: str = "transcript__meeting_date"):
    return Case(
        When(
            **{f"{field}__regex": MEETING_DATE_RE},
            then=ToDate(F(field), Value("MM-DD-YYYY")),
        ),
        When(
            **{f"{field}__regex": ISO_MEETING_DATE_RE},
            then=ToDate(F(field), Value("YYYY-MM-DD")),
        ),
        default=None,
        output_field=DateField(),
    )


def filter_by_meeting_date(qs, field: str, date_from: date | None, date_to: date | None):
    if date_from is None and date_to is None:
        return qs
    qs = qs.annotate(_meeting_day=meeting_date_annotation(field))
    if date_from is not None:
        qs = qs.filter(_meeting_day__gte=date_from)
    if date_to is not None:
        qs = qs.filter(_meeting_day__lte=date_to)
    return qs


def parse_stored_meeting_date(raw: str) -> date | None:
    text = (raw or "").strip()
    parts = re.split(r"[/-]", text)
    if len(parts) != 3:
        return None
    try:
        month, day, year = int(parts[0]), int(parts[1]), int(parts[2])
        return date(year, month, day)
    except ValueError:
        return None


def prose_calendar_days(text: str, default_year: int) -> list[date]:
    """Dates written as 'June 24' or 'June 24, 2026' in an answer."""
    found: list[date] = []
    seen: set[date] = set()
    for match in _PROSE_DATE_RE.finditer(text or ""):
        month = _MONTHS.get(match.group(1).lower())
        if not month:
            continue
        try:
            day = int(match.group(2))
            year = int(match.group(3)) if match.group(3) else default_year
            value = date(year, month, day)
        except ValueError:
            continue
        if value in seen:
            continue
        seen.add(value)
        found.append(value)
    return found
