"""Turn a chat question into a date window + search text before retrieve.

FRJ1's ``POST /api/chat`` path calls this before embeddings. ``banter_reply``
answers greetings and thanks so they never hit the archive. Civic questions go
through ``plan_question``.

``plan_question`` uses regex rules for relative dates (this week, this past week,
this month, this year, today, yesterday, how-many / all-time). Everything else
embeds the user's full question (or a follow-up's prior subject). No LLM planner.

Dates are America/New_York calendar days. ``search_text`` is what gets embedded;
empty search plus a date window means recap that span. Null dates mean search
the whole archive for the topic.
"""

from __future__ import annotations

import calendar
import random
import re
from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone

# Relative-time phrases stripped from search_text and used by _rules_plan.
# _ALL_TIME_RE / _COUNT_RE clear the date window. _ALL_TIME_FILLER_RE and
# _THIN_TOPIC_WORDS drop archive-noise follow-ups so history can supply the topic.
# _TODAY_RANGE_RE ("until today") is a span, not a single day.
_TIME_RE = re.compile(
    r"\b("
    r"so far this year|this calendar year|this past week|previous week|"
    r"past week|last week|this week|this month|this year|"
    r"so far this month|so far|"
    r"today|yesterday"
    r")\b",
    re.IGNORECASE,
)
_FILLER_RE = re.compile(
    r"\b("
    r"what happened|what have been|what has been|what was|what were|"
    r"tell me|please|in regards to|regarding|about"
    r")\b",
    re.IGNORECASE,
)
_COUNT_FILLER_RE = re.compile(
    r"\b(how many times|how many|how often|in total|total number)\b",
    re.IGNORECASE,
)
_ALL_TIME_RE = re.compile(
    r"\b("
    r"entire time(?: window)?"
    r"|all(?: of)?(?: the)?(?: available )?(?:time|articles|records|meetings)"
    r"|in total|overall|all time|all available"
    r"|whole(?: time)?(?: window|archive)?"
    r"|from the beginning"
    r")\b",
    re.IGNORECASE,
)
_COUNT_RE = re.compile(r"\bhow many\b|\bhow often\b|\bin total\b", re.IGNORECASE)
_ALL_TIME_FILLER_RE = re.compile(
    r"\b("
    r"the entire time window(?: that(?: is|'?s) available)?"
    r"|entire time window|entire time|"
    r"in all of the articles|all of the articles|all the articles|"
    r"that(?: is|'?s) available"
    r")\b",
    re.IGNORECASE,
)
_THIN_TOPIC_WORDS = frozenset(
    {
        "a",
        "all",
        "an",
        "and",
        "are",
        "articles",
        "available",
        "entire",
        "in",
        "is",
        "it",
        "meetings",
        "of",
        "records",
        "that",
        "how",
        "the",
        "them",
        "these",
        "this",
        "those",
        "time",
        "was",
        "what",
        "window",
    }
)
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_MONTH_WORD_RE = re.compile(
    r"\b("
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
    r")\b",
    re.IGNORECASE,
)
_MONTH_NUMBERS = (
    (1, re.compile(r"\bjan(?:uary)?\b", re.I)),
    (2, re.compile(r"\bfeb(?:ruary)?\b", re.I)),
    (3, re.compile(r"\bmar(?:ch)?\b", re.I)),
    (4, re.compile(r"\bapr(?:il)?\b", re.I)),
    (6, re.compile(r"\bjun(?:e)?\b", re.I)),
    (7, re.compile(r"\bjul(?:y)?\b", re.I)),
    (8, re.compile(r"\baug(?:ust)?\b", re.I)),
    (9, re.compile(r"\bsep(?:t(?:ember)?)?\b", re.I)),
    (10, re.compile(r"\boct(?:ober)?\b", re.I)),
    (11, re.compile(r"\bnov(?:ember)?\b", re.I)),
    (12, re.compile(r"\bdec(?:ember)?\b", re.I)),
)
_MAY_RE = re.compile(
    r"\b(?:in|during)\s+may\b|\bmay\s+of\b|\bmay\s+(?:19|20)\d{2}\b",
    re.IGNORECASE,
)
_RANGE_FILLER_RE = re.compile(
    r"\b("
    r"means|every day|each day|from|until|through|thru|up to|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june|july|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"first|1st|the"
    r")\b",
    re.IGNORECASE,
)
_TODAY_RANGE_RE = re.compile(
    r"\b(until|through|thru|up to|from)\b.{0,48}\btoday\b",
    re.IGNORECASE,
)
_LINK_FOLLOWUP_RE = re.compile(
    r"^(?:please\s+)?(?:(?:can|could|will)\s+you\s+)?"
    r"(?:give\s+me\s+|show\s+me\s+)?(?:a\s+|the\s+)?(?:link|source|url)\s*\??$",
    re.IGNORECASE,
)
_LIST_FOLLOWUP_RE = re.compile(
    r"^(?:(?:yea|yeah|yes|ok|okay|please)\s+)?list\s+(?:them|those|it|the votes)\s*\??$",
    re.IGNORECASE,
)
_BANTER_GREETING_RE = re.compile(
    r"^(hi+|hello|hey+|howdy|yo|sup|good (morning|afternoon|evening|night))[\s!.]*$",
    re.IGNORECASE,
)
_BANTER_THANKS_RE = re.compile(
    r"^(thanks|thank you|thx|ty)[\s!.]*$",
    re.IGNORECASE,
)
_BANTER_BYE_RE = re.compile(
    r"^(bye|goodbye|good night|see ya|later)[\s!.]*$",
    re.IGNORECASE,
)
_BANTER_OK_RE = re.compile(
    r"^(ok|okay|k|cool|got it|sounds good)[\s!.]*$",
    re.IGNORECASE,
)
_BANTER_STATUS_RE = re.compile(
    r"^(how are you|how'?s it going|what'?s up|whats up)[\s!?]*$",
    re.IGNORECASE,
)
_BANTER_CONFUSED_RE = re.compile(
    r"^(what|huh|wait|wait what|what was that|i don'?t (get it|understand)|confused)[\s!?.]*$",
    re.IGNORECASE,
)
_GREETING_LINES = (
    "Hi. Ask about meetings, Mirror stories, schools, housing, health, licenses, a person, or a street.",
    "Hi. Schools, housing, health, a contract, a neighborhood issue — if it's in the records, ask.",
    "Hi. I look up city hearings and published stories, not just votes and budgets.",
    "Hi. Try a headline you remember, a board, a street, or something neighbors fought over.",
)


@dataclass(frozen=True)
class QueryPlan:
    """Resolved retrieve filters for one chat turn.

    ``date_from`` / ``date_to`` are inclusive, or None for no calendar filter.
    ``topic`` is the subject after stripping relative-time filler.
    ``search_text`` is the embed query; empty means recap the date window.
    """

    date_from: date | None
    date_to: date | None
    topic: str
    search_text: str


def banter_reply(question: str) -> str | None:
    """Return a short social reply, or None so the archive path can run.

    Only whole-message greetings, thanks, goodbyes, okays, status, and
    confused one-liners match. Civic questions such as "what happened this
    week?" return None.
    """
    text = (question or "").strip()
    if not text:
        return None
    if _BANTER_GREETING_RE.match(text):
        return random.choice(_GREETING_LINES)
    if _BANTER_THANKS_RE.match(text):
        return "You're welcome."
    if _BANTER_BYE_RE.match(text):
        return "Bye."
    if _BANTER_OK_RE.match(text):
        return "Ask another question whenever you're ready."
    if _BANTER_STATUS_RE.match(text):
        return "Fine. What should I look up?"
    if _BANTER_CONFUSED_RE.match(text):
        return (
            "I look up Fall River meetings and Mirror stories. Ask about a topic, "
            "a place, a person, or a hearing — greetings don't search the archive."
        )
    return None


def local_today() -> date:
    """Today in Django's local timezone (America/New_York for this site)."""
    return timezone.localdate()


def week_window(today: date | None = None) -> tuple[date, date]:
    """Monday of the current week through today (America/New_York)."""
    day = today or local_today()
    monday = day - timedelta(days=day.weekday())
    return monday, day


def past_week_window(today: date | None = None) -> tuple[date, date]:
    """Trailing seven days ending today (includes 'this past week' / 'last week')."""
    day = today or local_today()
    return day - timedelta(days=6), day


def month_window(today: date | None = None) -> tuple[date, date]:
    """First of this month through today."""
    day = today or local_today()
    return date(day.year, day.month, 1), day


def year_window(today: date | None = None) -> tuple[date, date]:
    """January 1 of this year through today."""
    day = today or local_today()
    return date(day.year, 1, 1), day


def referential_followup(question: str) -> bool:
    """True when the turn points at the previous answer ("links to those meetings")."""
    words = re.findall(r"[a-z0-9']+", (question or "").lower())
    if not any(word in {"those", "these", "that", "them", "same", "previous", "above", "earlier"} for word in words):
        return False
    noise = _THIN_TOPIC_WORDS | {
        "can",
        "could",
        "please",
        "provide",
        "give",
        "show",
        "send",
        "some",
        "any",
        "to",
        "for",
        "me",
        "my",
        "you",
        "your",
        "link",
        "links",
        "url",
        "urls",
        "article",
        "articles",
        "story",
        "stories",
        "source",
        "sources",
        "record",
        "records",
        "meeting",
        "meetings",
    }
    return not any(word not in noise for word in words)


def _topic_from_question(question: str) -> str:
    """Strip relative-time and filler phrases, leaving the subject to embed.

    Returns empty when the leftover words are only archive noise ("the entire
    time window", "all of the articles") so a follow-up can reuse history.
    """
    text = (question or "").strip()
    if not text:
        return ""
    text = _TIME_RE.sub(" ", text)
    text = _FILLER_RE.sub(" ", text)
    text = _COUNT_FILLER_RE.sub(" ", text)
    text = _ALL_TIME_FILLER_RE.sub(" ", text)
    text = _YEAR_RE.sub(" ", text)
    text = _MONTH_WORD_RE.sub(" ", text)
    text = re.sub(r"[?.,!:;']+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    ranged = _RANGE_FILLER_RE.sub(" ", text)
    ranged = re.sub(r"\s+", " ", ranged).strip()
    if not ranged:
        return ""
    words = re.findall(r"[a-z0-9']+", text.lower())
    if not any(word not in _THIN_TOPIC_WORDS for word in words):
        return ""
    return text


def _turn_parts(turn) -> tuple[str, str]:
    if isinstance(turn, dict):
        return str(turn.get("role") or ""), str(turn.get("text") or "")
    return str(getattr(turn, "role", "") or ""), str(getattr(turn, "text", "") or "")


def _month_in(text: str) -> int | None:
    for number, pattern in _MONTH_NUMBERS:
        if pattern.search(text or ""):
            return number
    if _MAY_RE.search(text or ""):
        return 5
    return None


def _history_year(history) -> int | None:
    if not history:
        return None
    for turn in reversed(list(history)):
        role, text = _turn_parts(turn)
        if role != "user":
            continue
        years = [int(year) for year in _YEAR_RE.findall(text)]
        if years:
            return years[-1]
    return None


def _calendar_span(question: str, history) -> tuple[date, date] | None:
    """A named month and/or year, with a bare month keeping the prior year."""
    month = _month_in(question)
    years = [int(year) for year in _YEAR_RE.findall(question or "")]
    year = years[-1] if years else None
    if month is None and year is None:
        return None
    if year is None:
        year = _history_year(history)
    if year is None:
        return None
    if month is None:
        return date(year, 1, 1), date(year, 12, 31)
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _history_topic(history) -> str:
    """Most recent user turn that still has a subject after filler stripping."""
    if not history:
        return ""
    for turn in reversed(list(history)):
        role, text = _turn_parts(turn)
        if role != "user" or not text.strip():
            continue
        topic = _topic_from_question(text)
        if topic:
            return topic
    return ""


def _plan_with_topic(start: date, end: date, question: str, history) -> QueryPlan:
    """Build a dated plan; fall back to history when this turn has no subject."""
    topic = _topic_from_question(question) or _history_topic(history)
    return QueryPlan(date_from=start, date_to=end, topic=topic, search_text=topic)


def _rules_plan(question: str, today: date, history=None) -> QueryPlan | None:
    """Deterministic windows for common phrases. None means use the full question.

    "Until today" / "through today" is treated as a year-to-date range, not a
    single day. Count and all-time questions keep the topic and leave dates
    unset so retrieve searches the whole archive.
    """
    q = question.strip().lower()
    if not q:
        return None
    if re.search(r"\b(this past week|past week|last week|previous week)\b", q):
        start, end = past_week_window(today)
        return _plan_with_topic(start, end, question, history)
    if re.search(r"\bthis week\b", q):
        start, end = week_window(today)
        return _plan_with_topic(start, end, question, history)
    if re.search(r"\b(this year|so far this year|this calendar year)\b", q):
        start, end = year_window(today)
        return _plan_with_topic(start, end, question, history)
    if re.search(r"\b(this month|so far this month)\b", q):
        start, end = month_window(today)
        return _plan_with_topic(start, end, question, history)
    if re.search(r"\byesterday\b", q):
        y = today - timedelta(days=1)
        return _plan_with_topic(y, y, question, history)
    if re.search(r"\btoday\b", q) and not re.search(r"\btoday'?s date\b", q):
        if _TODAY_RANGE_RE.search(q):
            start, end = year_window(today)
            return _plan_with_topic(start, end, question, history)
        return _plan_with_topic(today, today, question, history)
    if _ALL_TIME_RE.search(q) or _COUNT_RE.search(q):
        topic = _topic_from_question(question) or _history_topic(history)
        if topic:
            return QueryPlan(date_from=None, date_to=None, topic=topic, search_text=topic)
    return None


def _finalize(plan: QueryPlan, question: str, history) -> QueryPlan:
    """Fill topic/search from this turn or history; clear dates for all-time."""
    if referential_followup(question):
        previous = _history_topic(history)
        return QueryPlan(
            date_from=None,
            date_to=None,
            topic=previous,
            search_text=previous,
        )
    topic = (plan.topic or plan.search_text or _topic_from_question(question) or _history_topic(history)).strip()
    search = (plan.search_text or topic).strip()
    date_from, date_to = plan.date_from, plan.date_to
    named_window = bool(_TIME_RE.search(question))
    if not named_window and (_ALL_TIME_RE.search(question) or _COUNT_RE.search(question)):
        date_from = None
        date_to = None
        search = topic or _history_topic(history)
    if not search:
        search = topic
    if not search and date_from is None and date_to is None:
        search = _history_topic(history)
    return QueryPlan(
        date_from=date_from,
        date_to=date_to,
        topic=topic,
        search_text=search,
    )


def plan_question(question: str, today: date | None = None, history=None) -> QueryPlan:
    """Resolve dates and embed text before retrieve.

    Regex rules first; otherwise embed the user's full question. Pass ``history``
    so follow-ups like "how many in total?" keep the prior subject.
    """
    day = today or local_today()
    text = (question or "").strip()
    if not text:
        return QueryPlan(date_from=None, date_to=None, topic="", search_text="")
    if _LINK_FOLLOWUP_RE.match(text) or _LIST_FOLLOWUP_RE.match(text):
        topic = _history_topic(history)
        return QueryPlan(date_from=None, date_to=None, topic=topic, search_text=topic)
    ruled = _rules_plan(text, day, history)
    if ruled is not None:
        return _finalize(ruled, text, history)
    span = _calendar_span(text, history)
    if span is not None:
        topic = _topic_from_question(text) or _history_topic(history)
        return QueryPlan(
            date_from=span[0],
            date_to=span[1],
            topic=topic,
            search_text=topic,
        )
    return _finalize(
        QueryPlan(date_from=None, date_to=None, topic="", search_text=text),
        text,
        history,
    )
