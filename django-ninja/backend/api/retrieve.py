"""Similarity search across the pgvector corpora.

FRJ1 retrieve walks five tables (anchors, articles, transcript chunks, minutes,
agendas), optionally filters by meeting date, then ranks by cosine similarity
when a query vector is present. A recap (no vector, dated window) is newest
first. Each source is queried for ``k`` rows, merged, sorted, and truncated.

``attach_articles`` fills Mirror story links from a hit's YouTube id.
``attach_mentioned_meetings`` adds a video when the written answer names a
meeting day that retrieve missed. ``answer_from_hits`` is the extractive
fallback if Grok is down.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from datetime import date
import re

from django.db.models import QuerySet, Q
from pgvector.django import CosineDistance

from api.chat_plan import local_today
from api.meeting_dates import (
    filter_by_meeting_date,
    meeting_date_annotation,
    parse_stored_meeting_date,
    prose_calendar_days,
)
from api.models import (
    AgendaChunk,
    Anchor,
    Article,
    MeetingMinuteChunk,
    Transcript,
    TranscriptChunk,
)
from api.models.category import category_name
from api.rag_constants import (
    ALL_SOURCES,
    SOURCE_AGENDAS,
    SOURCE_ANCHORS,
    SOURCE_ARTICLES,
    SOURCE_MINUTES,
    SOURCE_TRANSCRIPTS,
)


@dataclass(frozen=True)
class RetrieveHit:
    """One ranked record passed to the writer and the chat API.

    ``source`` is a rag_constants name. ``score`` is 1 minus cosine distance
    (higher is closer). Clock fields and ``youtube_id`` are set for video
    rows; articles also carry ``article_slug`` / ``article_title``. Minutes
    and agendas usually have a meeting date but no watch URL.
    """

    source: str
    text: str
    citation: str
    score: float
    meeting_date: str
    committee: str
    row_id: int
    page_number: int | None = None
    youtube_id: str = ""
    timestamp: str = ""
    timestamp_seconds: int | None = None
    article_slug: str = ""
    article_title: str = ""


def _clock_label(seconds, timestamp_string: str = "") -> str:
    """Prefer a stored clock string; otherwise format seconds as M:SS or H:MM:SS."""
    stamp = (timestamp_string or "").strip().strip("[]")
    if stamp:
        return stamp
    if seconds is None:
        return ""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _int_seconds(value) -> int | None:
    """Coerce timestamp seconds for YouTube ``t=`` links; None stays None."""
    if value is None:
        return None
    return int(value)


def youtube_watch_url(youtube_id: str, seconds: int | None) -> str:
    """Watch URL, with ``&t=`` only when a timestamp in seconds is known."""
    video_id = (youtube_id or "").strip()
    if not video_id:
        return ""
    if seconds is None:
        return f"https://www.youtube.com/watch?v={video_id}"
    return f"https://www.youtube.com/watch?v={video_id}&t={max(0, int(seconds))}s"


def _plain_fact(text: str) -> str:
    """Drop the 'Date: … | Fact:' prefix used on embedded anchor rows."""
    body = (text or "").strip()
    if " | Fact: " in body:
        body = body.split(" | Fact: ", 1)[-1].strip()
    return body


def _committee_name(obj) -> str:
    """Committee on the row, else the linked transcript's category name."""
    if getattr(obj, "committee_id", None) and obj.committee:
        return obj.committee.name
    transcript = getattr(obj, "transcript", None)
    if (
        transcript is not None
        and getattr(transcript, "category_id", None)
        and transcript.category
    ):
        return transcript.category.name
    return ""


def _anchor_citation(anchor: Anchor) -> str:
    """Headline · clock · youtube_id for desk citations (not shown to readers)."""
    headline = (anchor.anchor_headline or "").strip()
    stamp = (anchor.timestamp_string or "").strip()
    youtube_id = anchor.youtube_id
    parts = [part for part in (headline, stamp, youtube_id) if part]
    return " · ".join(parts) or f"anchor {anchor.pk}"


def _transcript_citation(chunk: TranscriptChunk) -> str:
    """Video title · start clock for a transcript chunk."""
    youtube_id = ""
    title = ""
    if chunk.transcript_id and chunk.transcript:
        youtube_id = chunk.transcript.youtube_id or ""
        title = (chunk.transcript.video_title or "").strip()
    stamp = _clock_label(chunk.start_seconds)
    parts = [part for part in (title or youtube_id, stamp) if part]
    return " · ".join(parts) or f"transcript chunk {chunk.pk}"


def document_preview_url(source: str, row_id: int, page_number: int | None) -> str:
    """In-site preview for a minutes or agenda chunk. Empty for other sources."""
    if source == SOURCE_MINUTES:
        kind = "minutes"
    elif source == SOURCE_AGENDAS:
        kind = "agenda"
    else:
        return ""
    page = page_number or 1
    return f"/documents/preview/?kind={kind}&id={row_id}&page={page}"


def hit_day(raw: str) -> date:
    """Calendar day for MM-DD-YYYY transcript dates and YYYY-MM-DD file dates."""
    text = (raw or "").strip()
    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return date.min
    return parse_stored_meeting_date(text) or date.min


_VOTE_WORD_RE = re.compile(r"\bvot\w*\b", re.IGNORECASE)
_RECENT_LIST_RE = re.compile(r"\b(recent|latest|newest|list|numbered)\b", re.IGNORECASE)


def wants_recent_votes(text: str) -> bool:
    """True when the reader wants a recency-ordered set of votes, not a topic search."""
    q = text or ""
    return bool(_VOTE_WORD_RE.search(q) and _RECENT_LIST_RE.search(q))


def _recent_vote_hits(
    wanted: set[str],
    *,
    limit: int,
    date_from: date | None,
    date_to: date | None,
) -> list[RetrieveHit]:
    """Newest vote rows across the selected sources, capped at ``limit``."""
    hits: list[RetrieveHit] = []
    today = local_today()
    if SOURCE_ANCHORS in wanted:
        qs = Anchor.objects.select_related("transcript", "transcript__category").filter(
            has_official_vote=True
        )
        qs = filter_by_meeting_date(qs, "transcript__meeting_date", date_from, date_to)
        if date_from is None and date_to is None:
            qs = qs.annotate(
                _meeting_day=meeting_date_annotation("transcript__meeting_date")
            )
        qs = qs.filter(_meeting_day__isnull=False, _meeting_day__lte=today).order_by(
            "-_meeting_day", "-id"
        )
        for row in qs[:limit]:
            meeting = ""
            youtube_id = ""
            if row.transcript_id and row.transcript:
                meeting = (row.transcript.meeting_date or "").strip()
                youtube_id = row.transcript.youtube_id or ""
            hits.append(
                RetrieveHit(
                    source=SOURCE_ANCHORS,
                    text=row.text_to_embed or row.anchor_text,
                    citation=_anchor_citation(row),
                    score=1.0,
                    meeting_date=meeting,
                    committee=_committee_name(row),
                    row_id=row.pk,
                    youtube_id=youtube_id,
                    timestamp=_clock_label(row.timestamp_seconds, row.timestamp_string),
                    timestamp_seconds=_int_seconds(row.timestamp_seconds),
                )
            )
    for source, model in (
        (SOURCE_MINUTES, MeetingMinuteChunk),
        (SOURCE_AGENDAS, AgendaChunk),
    ):
        if source not in wanted:
            continue
        qs = model.objects.select_related("committee").filter(text__icontains="voted")
        qs = filter_by_meeting_date(qs, "meeting_date", date_from, date_to)
        rows = [
            row
            for row in qs.order_by("-meeting_date", "-id")[: limit * 8]
            if date.min < hit_day(row.meeting_date) <= today
        ][:limit]
        kind = "minutes" if source == SOURCE_MINUTES else "agenda"
        for row in rows:
            hits.append(
                RetrieveHit(
                    source=source,
                    text=row.text,
                    citation=_pdf_citation(row, kind),
                    score=1.0,
                    meeting_date=row.meeting_date,
                    committee=_committee_name(row),
                    row_id=row.pk,
                    page_number=row.page_number,
                )
            )
    hits = [hit for hit in hits if date.min < hit_day(hit.meeting_date) <= today]
    hits.sort(key=lambda hit: hit_day(hit.meeting_date), reverse=True)
    return hits[:limit]


def _pdf_citation(chunk, kind: str) -> str:
    """Kind · date · filename · page for minutes and agenda chunks."""
    page = f"p.{chunk.page_number}" if chunk.page_number else ""
    date = (chunk.meeting_date or "").strip()
    name = chunk.source_path.rsplit("/", 1)[-1]
    parts = [part for part in (kind, date, name, page) if part]
    return " · ".join(parts)


def _search_queryset(qs, vector, k: int):
    """Skip rows with no embedding. Rank by cosine distance when a vector is set."""
    qs = qs.exclude(embedding=None)
    if vector is None:
        return list(qs[:k])
    return list(
        qs.annotate(distance=CosineDistance("embedding", vector)).order_by("distance")[
            :k
        ]
    )


def _hit_score(row) -> float:
    """1 minus cosine distance; 1.0 when the row was not distance-ranked."""
    distance = getattr(row, "distance", None)
    if distance is None:
        return 1.0
    return 1.0 - float(distance)


_KEYWORD_STOP = frozenset(
    {
        "about",
        "after",
        "again",
        "all",
        "and",
        "any",
        "are",
        "ask",
        "asked",
        "been",
        "before",
        "but",
        "can",
        "common",
        "complaints",
        "concerns",
        "coverage",
        "did",
        "disputes",
        "does",
        "for",
        "from",
        "give",
        "got",
        "had",
        "has",
        "have",
        "happen",
        "happened",
        "happens",
        "how",
        "into",
        "issues",
        "its",
        "fall",
        "look",
        "looked",
        "looking",
        "mirror",
        "records",
        "articles",
        "meetings",
        "please",
        "regarding",
        "river",
        "search",
        "searched",
        "show",
        "shows",
        "tell",
        "just",
        "know",
        "many",
        "more",
        "most",
        "much",
        "not",
        "our",
        "out",
        "problems",
        "relationship",
        "say",
        "said",
        "she",
        "some",
        "surrounding",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "time",
        "total",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)


def literal_search_terms(text: str) -> list[str]:
    """Distinct tokens worth a literal substring pass (names, streets, rare words)."""
    raw = re.findall(r"[a-z0-9']{3,}", (text or "").lower())
    seen: set[str] = set()
    terms: list[str] = []
    for word in raw:
        cleaned = word.strip("'")
        if len(cleaned) < 3 or cleaned in _KEYWORD_STOP or cleaned in seen:
            continue
        seen.add(cleaned)
        terms.append(cleaned)
    return terms[:10]


def _normalize_match_text(text: str) -> str:
    """Lowercase alnum-only form for SnoOwl / sno owl style matching."""
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _fuzzy_term_pattern(term: str) -> re.Pattern[str] | None:
    letters = re.findall(r"[a-z0-9]", (term or "").lower())
    if len(letters) < 3:
        return None
    pattern = r"[^\w]*".join(re.escape(letter) for letter in letters)
    return re.compile(pattern, re.IGNORECASE)


def _term_match_positions(raw: str, term: str) -> list[int]:
    positions: list[int] = []
    lower = (raw or "").lower()
    needle = (term or "").lower()
    if not lower or not needle:
        return positions
    start = 0
    while True:
        pos = lower.find(needle, start)
        if pos < 0:
            break
        positions.append(pos)
        start = pos + max(1, len(needle))
    norm = _normalize_match_text(raw)
    collapsed = _normalize_match_text(term)
    if collapsed and collapsed not in needle:
        start = 0
        while True:
            pos = norm.find(collapsed, start)
            if pos < 0:
                break
            body_pos = _norm_index_to_body_index(raw, pos)
            if body_pos >= 0:
                positions.append(body_pos)
            start = pos + max(1, len(collapsed))
    pattern = _fuzzy_term_pattern(term)
    if pattern is not None:
        positions.extend(match.start() for match in pattern.finditer(raw))
    return sorted(set(positions))


def _norm_index_to_body_index(raw: str, norm_index: int) -> int:
    seen = 0
    for index, char in enumerate(raw):
        if char.isalnum():
            if seen == norm_index:
                return index
            seen += 1
    return max(0, len(raw) - 1)


def _term_matches(raw: str, term: str) -> bool:
    return bool(_term_match_positions(raw, term))


def search_needles(text: str) -> list[str]:
    """Search tokens plus collapsed pairs (sno + owl -> snoowl)."""
    terms = literal_search_terms(text)
    needles: list[str] = list(terms)
    seen = set(terms)
    words = [
        word.strip("'")
        for word in re.findall(r"[a-z0-9']+", (text or "").lower())
        if word.strip("'")
    ]
    for left, right in zip(words, words[1:]):
        if left in _KEYWORD_STOP or right in _KEYWORD_STOP:
            continue
        if len(left) < 2 or len(right) < 2:
            continue
        collapsed = left + right
        if collapsed not in seen and len(collapsed) >= 4:
            seen.add(collapsed)
            needles.append(collapsed)
    return needles[:12]


def _clean_topic_phrase(topic: str) -> str:
    """Drop Fall River boilerplate; keep the subject (e.g. algae)."""
    text = (topic or "").strip(" ?.,!\"'")
    if not text:
        return ""
    boilerplate = re.compile(
        r"(?:"
        r"\s+and\s+(?:its|it's|their)\s+relationship\s+to\s+fall\s+river"
        r"|\s+(?:and\s+)?relationship\s+to\s+fall\s+river"
        r"|\s+(?:in|for|around|at)\s+fall\s+river"
        r"|\s+and\s+fall\s+river"
        r")\s*$",
        re.IGNORECASE,
    )
    while True:
        cleaned = boilerplate.sub("", text).strip(" ?.,!")
        if cleaned == text:
            break
        text = cleaned
    parts = re.split(r"\s+and\s+", text, maxsplit=1, flags=re.IGNORECASE)
    if len(parts) == 2 and re.search(
        r"\b(?:relationship|connection|ties|link)\b", parts[1], re.IGNORECASE
    ):
        text = parts[0].strip(" ?.,!")
    text = re.sub(r"^(?:the|a|an)\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b(?:this year|so far this year|this month|this week|so far)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", text).strip(" ?.,!")


def _topic_phrase(text: str) -> str:
    patterns = (
        r"\bwhat (?:has|have|did) (.+?) said about (?:the )?(.+?)(?:\?|$)",
        r"\b(?:was|were|is|are) there (?:a |an )?(?:controversy|problem|issue|fight|dispute|scandal|debate) (?:on|about|over|with|regarding) (?:the )?(.+?)(?:\?|$)",
        r"\b(?:what(?:'s| is)|whats)\s+(?:the\s+)?story\s+(?:behind|of|about)\s+(.+?)(?:\?|$)",
        r"\bstory\s+(?:behind|of|about)\s+(.+?)(?:\?|$)",
        r"\b(?:search|look)\s+up\s+[\"']?(.+?)[\"']?\s*(?:\?|$)",
        r"\bwhat about\s+(.+?)(?:\?|$)",
        r"\b(?:has|have)\s+(.+?)\s+ever\b",
        r"\b(?:what do you know about|what do we know about|do you know about|know about)\s+(.+?)(?:\?|$)",
        r"\bwhat are (?:the )?(?:common |major |main |biggest )?"
        r"(?:issues|problems|concerns|complaints|disputes)"
        r"(?:\s+(?:with|about|around|regarding|surrounding|over|on))?\s+(.+?)(?:\?|$)",
        r"\b(?:issues|problems|concerns|complaints|disputes)\s+"
        r"(?:with|about|around|regarding|surrounding|over|on)\s+(.+?)(?:\?|$)",
        r"\bcoverage\s+(?:of|on|about|for|regarding)\s+(.+?)(?:\?|$)",
        r"\b(?:tell me|what happened|what's|what is|what are|has|have|had|is|are|was|were)\s+"
        r"(?:there\s+)?(?:been\s+)?(?:a\s+)?(?:problem with|issues with|trouble with|concerns about)?\s*"
        r"(?:with|about|regarding)\s+(.+?)(?:\?|$)",
        r"\b(?:has|have|had|is|are|was|were)\s+(.+?)\s+(?:been\s+)?(?:a\s+)?"
        r"(?:problem|issue|concern|factor|topic)(?:\?|$)",
        r"\bsurrounding\s+(.+?)(?:\?|$)",
        r"\babout\s+(.+?)(?:\?|$|\b(?:in|at|on|during|from|for|with)\b)",
    )
    for pattern in patterns:
        match = re.search(pattern, (text or ""), flags=re.IGNORECASE)
        if match:
            phrase = " ".join(part.strip() for part in match.groups() if part)
            return _clean_topic_phrase(phrase)
    return ""


def chat_subject(question: str, search_text: str = "") -> str:
    """Subject for embed, Typesense, and keyword search — strips question filler."""
    topic = _clean_topic_phrase(_topic_phrase(question) or "")
    if topic:
        return topic
    ordered = _specific_terms_in_order(question)
    if not ordered:
        ordered = _specific_terms_in_order(search_text)
    if not ordered:
        return (search_text or question).strip()
    if len(ordered) == 1:
        return ordered[0]
    return " ".join(ordered[:4])


def _specific_terms_in_order(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for word in re.findall(r"[a-z0-9']+", (text or "").lower()):
        cleaned = word.strip("'")
        if len(cleaned) < 3 or cleaned in _KEYWORD_STOP or cleaned in seen:
            continue
        seen.add(cleaned)
        out.append(cleaned)
    return out


def chat_search_needles(question: str, search_text: str = "") -> list[str]:
    """Specific needles for chat retrieve — never generic question filler."""
    needles = search_needles(chat_subject(question, search_text))
    if not needles:
        return []
    compounds = _compound_needles(needles)
    literals = [needle for needle in needles if needle not in compounds]
    long_literals = sorted(literals, key=len, reverse=True)
    short_literals = [needle for needle in literals if len(needle) < 4]
    ordered: list[str] = []
    seen: set[str] = set()
    for needle in compounds + long_literals + short_literals:
        if needle in seen:
            continue
        seen.add(needle)
        ordered.append(needle)
    return ordered[:8]


def chat_question_needles(question: str, search_text: str = "") -> list[str]:
    """Backward-compatible alias for chat_search_needles."""
    return chat_search_needles(question, search_text)


def hits_match_topic(
    hits: list[RetrieveHit], question: str, *, search_text: str = ""
) -> bool:
    """True when retrieved rows mention the question's subject."""
    needles = chat_search_needles(question, search_text)
    if not needles:
        return bool(hits)
    compounds = _compound_needles(needles)
    check = compounds if compounds else sorted(needles, key=len, reverse=True)[:3]
    for hit in hits:
        hay = " ".join(
            part for part in (hit.text, hit.article_title, hit.citation) if part
        )
        if any(_term_matches(hay, needle) for needle in check):
            return True
    return False


def _compound_needles(terms: list[str]) -> list[str]:
    return [term for term in terms if len(term) >= 6]


def _keyword_match_score(text: str, terms: list[str]) -> float:
    if not (text or "").strip() or not terms:
        return 0.0
    compounds = _compound_needles(terms)
    if compounds and any(_term_matches(text, compound) for compound in compounds):
        return 1.0
    hits = sum(1 for term in terms if _term_matches(text, term))
    return hits / len(terms)


def _excerpt_needles(body: str, question: str, extra: str = "") -> list[str]:
    needles = chat_search_needles(question, extra)
    if not needles:
        needles = search_needles(f"{question} {extra}".strip())

    scored: list[tuple[float, str]] = []
    for needle in needles:
        hits = len(_term_match_positions(body, needle))
        if hits == 0:
            continue
        weight = max(len(needle), 4) / hits
        scored.append((weight, needle))
    if not scored:
        return needles
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [needle for _, needle in scored[:6]]


def record_excerpt_for_question(
    text: str,
    question: str,
    *,
    extra: str = "",
    max_chars: int,
) -> str:
    """Prefer a window that includes query terms, not always the article lead."""
    body = (text or "").strip()
    if len(body) <= max_chars:
        return body

    needles = _excerpt_needles(body, question, extra=extra)
    if not needles:
        needles = search_needles(f"{question} {extra}".strip())
    positions: list[int] = []
    for needle in needles:
        positions.extend(_term_match_positions(body, needle))
    if not positions:
        return body[:max_chars]

    best_start = 0
    best_count = -1
    for anchor in positions:
        start = max(0, anchor - max_chars // 4)
        if start + max_chars > len(body):
            start = max(0, len(body) - max_chars)
        end = start + max_chars
        count = sum(1 for pos in positions if start <= pos < end)
        if count > best_count:
            best_count = count
            best_start = start

    excerpt = body[best_start : best_start + max_chars].strip()
    prefix = "…" if best_start > 0 else ""
    suffix = "…" if best_start + max_chars < len(body) else ""
    return f"{prefix}{excerpt}{suffix}"


def _keyword_hit_score(match: float, *, compound: bool = False) -> float:
    """Keyword-only rows sit just below strong vector matches but above weak ones."""
    if match <= 0:
        return 0.0
    if compound:
        return 0.98
    return min(0.92, 0.52 + (0.38 * match))


def _keyword_row_score(text: str, terms: list[str]) -> float:
    match = _keyword_match_score(text, terms)
    compounds = _compound_needles(terms)
    compound = bool(compounds) and any(
        _term_matches(text, compound) for compound in compounds
    )
    return _keyword_hit_score(match, compound=compound)


def _filter_terms(needles: list[str]) -> list[str]:
    """Strict DB gate terms — compounds or the longest specific literals."""
    if not needles:
        return []
    compounds = _compound_needles(needles)
    if compounds:
        return compounds[:2]
    long_terms = sorted({needle for needle in needles if len(needle) >= 4}, key=len, reverse=True)
    if len(long_terms) >= 2:
        return long_terms[:2]
    if long_terms:
        return long_terms[:1]
    return needles[:1]


def _keyword_sql_terms(terms: list[str]) -> list[str]:
    """Terms safe to require in SQL. Collapsed pairs (jasielcorreia) stay in scoring."""
    collapsed = {
        left + right
        for left in terms
        for right in terms
        if left != right and left + right in terms
    }
    kept = [term for term in terms if term not in collapsed]
    return kept or list(terms)


def _keyword_filter(terms: list[str], *fields: str) -> Q:
    filters = _filter_terms(terms)
    if not filters:
        return Q()
    combined: Q | None = None
    for term in filters:
        term_q = Q()
        for field in fields:
            term_q |= Q(**{f"{field}__icontains": term})
        combined = term_q if combined is None else combined & term_q
    return combined or Q()


def _top_keyword_rows(rows, terms: list[str], text_getter, limit: int):
    compounds = _compound_needles(terms)

    def _compound_row(row) -> bool:
        text = text_getter(row)
        return bool(compounds) and any(_term_matches(text, compound) for compound in compounds)

    scored = [
        (row, _keyword_match_score(text_getter(row), terms), _compound_row(row))
        for row in rows
    ]
    scored.sort(key=lambda pair: (pair[2], pair[1]), reverse=True)
    return [row for row, match, _compound in scored[:limit] if match > 0]


def _merge_retrieve_hits(
    primary: list[RetrieveHit], secondary: list[RetrieveHit], *, k: int
) -> list[RetrieveHit]:
    merged: dict[tuple[str, int], RetrieveHit] = {}
    for hit in primary + secondary:
        key = (hit.source, hit.row_id)
        existing = merged.get(key)
        if existing is None:
            merged[key] = hit
            continue
        score = max(existing.score, hit.score)
        if existing.score > 0 and hit.score > 0:
            score = min(1.0, score + 0.06)
        merged[key] = replace(existing, score=score)
    ordered = sorted(merged.values(), key=lambda row: row.score, reverse=True)
    return ordered[:k]


def _keyword_retrieve(
    terms: list[str],
    *,
    wanted: set[str],
    per_source: int,
    date_from: date | None,
    date_to: date | None,
) -> list[RetrieveHit]:
    """Literal substring search to catch obscure names vector search can miss."""
    if not terms:
        return []
    sql_terms = _keyword_sql_terms(terms)
    hits: list[RetrieveHit] = []
    fetch_limit = max(per_source * 4, 12)

    if SOURCE_ANCHORS in wanted:
        qs = Anchor.objects.select_related("transcript", "transcript__category")
        qs = filter_by_meeting_date(qs, "transcript__meeting_date", date_from, date_to)
        qs = qs.filter(
            _keyword_filter(sql_terms, "text_to_embed", "anchor_text", "anchor_headline")
        )[:fetch_limit]
        rows = _top_keyword_rows(
            list(qs),
            terms,
            lambda row: " ".join(
                part
                for part in (row.text_to_embed, row.anchor_text, row.anchor_headline)
                if part
            ),
            per_source,
        )
        for row in rows:
            row_text = " ".join(
                part
                for part in (row.text_to_embed, row.anchor_text, row.anchor_headline)
                if part
            )
            hits.append(
                RetrieveHit(
                    source=SOURCE_ANCHORS,
                    text=row.text_to_embed or row.anchor_text,
                    citation=_anchor_citation(row),
                    score=_keyword_row_score(row_text, terms),
                    meeting_date=(
                        (row.transcript.meeting_date or "").strip()
                        if row.transcript_id and row.transcript
                        else ""
                    ),
                    committee=_committee_name(row),
                    row_id=row.pk,
                    youtube_id=row.youtube_id,
                    timestamp=_clock_label(row.timestamp_seconds, row.timestamp_string),
                    timestamp_seconds=_int_seconds(row.timestamp_seconds),
                )
            )

    if SOURCE_ARTICLES in wanted:
        qs = Article.objects.select_related(
            "transcript", "transcript__category", "category"
        )
        qs = filter_by_meeting_date(qs, "transcript__meeting_date", date_from, date_to)
        qs = qs.filter(
            _keyword_filter(sql_terms, "title", "content", "bullet_points")
        )[:fetch_limit]
        article_k = min(per_source, 8) if len(wanted) > 1 else per_source
        rows = _top_keyword_rows(
            list(qs),
            terms,
            lambda row: row.text_to_embed(),
            article_k,
        )
        for row in rows:
            youtube_id = (row.youtube_id or "").strip()
            meeting_date = ""
            if row.transcript_id and row.transcript:
                meeting_date = (row.transcript.meeting_date or "").strip()
            title = (row.title or "").strip()
            body = row.text_to_embed()
            hits.append(
                RetrieveHit(
                    source=SOURCE_ARTICLES,
                    text=body,
                    citation=title or f"article {row.pk}",
                    score=_keyword_row_score(body, terms),
                    meeting_date=meeting_date,
                    committee=category_name(row),
                    row_id=row.pk,
                    youtube_id=youtube_id,
                    article_slug=(row.slug or "").strip(),
                    article_title=title,
                )
            )

    if SOURCE_TRANSCRIPTS in wanted:
        qs = TranscriptChunk.objects.select_related(
            "transcript", "committee", "transcript__category"
        )
        qs = filter_by_meeting_date(qs, "transcript__meeting_date", date_from, date_to)
        qs = qs.filter(_keyword_filter(sql_terms, "text"))[:fetch_limit]
        rows = _top_keyword_rows(list(qs), terms, lambda row: row.text, per_source)
        for row in rows:
            youtube_id = ""
            if row.transcript_id and row.transcript:
                youtube_id = row.transcript.youtube_id or ""
            hits.append(
                RetrieveHit(
                    source=SOURCE_TRANSCRIPTS,
                    text=row.text,
                    citation=_transcript_citation(row),
                    score=_keyword_row_score(row.text, terms),
                    meeting_date=row.meeting_date
                    or (
                        (row.transcript.meeting_date or "").strip()
                        if row.transcript_id and row.transcript
                        else ""
                    ),
                    committee=_committee_name(row),
                    row_id=row.pk,
                    youtube_id=youtube_id,
                    timestamp=_clock_label(row.start_seconds),
                    timestamp_seconds=_int_seconds(row.start_seconds),
                )
            )

    if SOURCE_MINUTES in wanted:
        qs = MeetingMinuteChunk.objects.select_related("committee")
        qs = filter_by_meeting_date(qs, "meeting_date", date_from, date_to)
        qs = qs.filter(_keyword_filter(sql_terms, "text"))[:fetch_limit]
        rows = _top_keyword_rows(list(qs), terms, lambda row: row.text, per_source)
        for row in rows:
            hits.append(
                RetrieveHit(
                    source=SOURCE_MINUTES,
                    text=row.text,
                    citation=_pdf_citation(row, "minutes"),
                    score=_keyword_row_score(row.text, terms),
                    meeting_date=row.meeting_date,
                    committee=_committee_name(row),
                    row_id=row.pk,
                    page_number=row.page_number,
                )
            )

    if SOURCE_AGENDAS in wanted:
        qs = AgendaChunk.objects.select_related("committee")
        qs = filter_by_meeting_date(qs, "meeting_date", date_from, date_to)
        qs = qs.filter(_keyword_filter(sql_terms, "text"))[:fetch_limit]
        rows = _top_keyword_rows(list(qs), terms, lambda row: row.text, per_source)
        for row in rows:
            hits.append(
                RetrieveHit(
                    source=SOURCE_AGENDAS,
                    text=row.text,
                    citation=_pdf_citation(row, "agenda"),
                    score=_keyword_row_score(row.text, terms),
                    meeting_date=row.meeting_date,
                    committee=_committee_name(row),
                    row_id=row.pk,
                    page_number=row.page_number,
                )
            )

    return hits


def _typesense_article_retrieve(subject: str, *, limit: int = 12) -> list[RetrieveHit]:
    """Typesense title/body search for Mirror articles (typo-tolerant infix on title)."""
    from api.typesense_articles import TypesenseUnavailable, search_articles

    topic = _clean_topic_phrase((subject or "").strip())
    if not topic:
        return []
    try:
        page = search_articles(topic, limit=limit)
    except TypesenseUnavailable:
        return []
    slugs = [item.slug for item in page.items if item.slug]
    if not slugs:
        return []
    rows = {
        row.slug: row
        for row in Article.objects.filter(slug__in=slugs).select_related(
            "transcript", "transcript__category", "category"
        )
    }
    hits: list[RetrieveHit] = []
    for index, item in enumerate(page.items):
        row = rows.get(item.slug or "")
        if row is None:
            continue
        youtube_id = (row.youtube_id or "").strip()
        meeting_date = ""
        if row.transcript_id and row.transcript:
            meeting_date = (row.transcript.meeting_date or "").strip()
        title = (row.title or "").strip()
        hits.append(
            RetrieveHit(
                source=SOURCE_ARTICLES,
                text=row.text_to_embed(),
                citation=title or f"article {row.pk}",
                score=max(0.85, 0.97 - (index * 0.01)),
                meeting_date=meeting_date,
                committee=category_name(row),
                row_id=row.pk,
                youtube_id=youtube_id,
                article_slug=(row.slug or "").strip(),
                article_title=title,
            )
        )
    return hits


def _recap_order(qs, query_vector, date_from: date | None, date_to: date | None):
    """Newest-first only when a date window annotated ``_meeting_day``.

    Similarity search keeps the queryset unordered here; cosine ranking happens
    in ``_search_queryset``. A recap with no vector sorts by meeting day.
    """
    if query_vector is not None:
        return qs
    if date_from or date_to:
        return qs.order_by("-_meeting_day", "-id")
    return qs.order_by("-id")


def retrieve(
    query_vector: list[float] | None,
    *,
    sources: list[str] | None = None,
    k: int = 8,
    date_from: date | None = None,
    date_to: date | None = None,
    keyword_text: str | None = None,
) -> list[RetrieveHit]:
    """Search the requested corpora and return the top ``k`` hits.

    ``query_vector`` is an OpenAI embedding of the plan's search_text, or None
    for a dated recap (newest first). ``date_from`` / ``date_to`` are inclusive
    America/New_York days parsed from stored MM-DD-YYYY meeting_date text.
    ``keyword_text`` adds a literal substring pass for obscure names and phrases
    that pure vector search can miss. Articles are capped at 6 when mixed with
    other sources so they do not crowd out hearing rows. Hits are then linked
    to published stories.
    """
    wanted = set(sources or ALL_SOURCES)
    per_source = max(k, 1)
    if wants_recent_votes(keyword_text or ""):
        vote_hits = _recent_vote_hits(
            wanted,
            limit=min(max(k, 1), 50),
            date_from=date_from,
            date_to=date_to,
        )
        if vote_hits:
            return attach_articles(vote_hits)
    hits: list[RetrieveHit] = []

    if SOURCE_ANCHORS in wanted:
        qs: QuerySet = Anchor.objects.select_related(
            "transcript", "transcript__category"
        )
        qs = filter_by_meeting_date(qs, "transcript__meeting_date", date_from, date_to)
        qs = _recap_order(qs, query_vector, date_from, date_to)
        rows = _search_queryset(qs, query_vector, per_source)
        for row in rows:
            hits.append(
                RetrieveHit(
                    source=SOURCE_ANCHORS,
                    text=row.text_to_embed or row.anchor_text,
                    citation=_anchor_citation(row),
                    score=_hit_score(row),
                    meeting_date=(
                        (row.transcript.meeting_date or "").strip()
                        if row.transcript_id and row.transcript
                        else ""
                    ),
                    committee=_committee_name(row),
                    row_id=row.pk,
                    youtube_id=row.youtube_id,
                    timestamp=_clock_label(row.timestamp_seconds, row.timestamp_string),
                    timestamp_seconds=_int_seconds(row.timestamp_seconds),
                )
            )

    if SOURCE_ARTICLES in wanted:
        qs = Article.objects.select_related(
            "transcript", "transcript__category", "category"
        )
        qs = filter_by_meeting_date(qs, "transcript__meeting_date", date_from, date_to)
        qs = _recap_order(qs, query_vector, date_from, date_to)
        article_k = min(per_source, 6) if len(wanted) > 1 else per_source
        rows = _search_queryset(qs, query_vector, article_k)
        for row in rows:
            youtube_id = (row.youtube_id or "").strip()
            meeting_date = ""
            if row.transcript_id and row.transcript:
                meeting_date = (row.transcript.meeting_date or "").strip()
            title = (row.title or "").strip()
            hits.append(
                RetrieveHit(
                    source=SOURCE_ARTICLES,
                    text=row.text_to_embed(),
                    citation=title or f"article {row.pk}",
                    score=_hit_score(row),
                    meeting_date=meeting_date,
                    committee=category_name(row),
                    row_id=row.pk,
                    youtube_id=youtube_id,
                    article_slug=(row.slug or "").strip(),
                    article_title=title,
                )
            )

    if SOURCE_TRANSCRIPTS in wanted:
        qs = TranscriptChunk.objects.select_related(
            "transcript", "committee", "transcript__category"
        )
        qs = filter_by_meeting_date(qs, "transcript__meeting_date", date_from, date_to)
        qs = _recap_order(qs, query_vector, date_from, date_to)
        rows = _search_queryset(qs, query_vector, per_source)
        for row in rows:
            youtube_id = ""
            if row.transcript_id and row.transcript:
                youtube_id = row.transcript.youtube_id or ""
            hits.append(
                RetrieveHit(
                    source=SOURCE_TRANSCRIPTS,
                    text=row.text,
                    citation=_transcript_citation(row),
                    score=_hit_score(row),
                    meeting_date=row.meeting_date
                    or (
                        (row.transcript.meeting_date or "").strip()
                        if row.transcript_id and row.transcript
                        else ""
                    ),
                    committee=_committee_name(row),
                    row_id=row.pk,
                    youtube_id=youtube_id,
                    timestamp=_clock_label(row.start_seconds),
                    timestamp_seconds=_int_seconds(row.start_seconds),
                )
            )

    if SOURCE_MINUTES in wanted:
        qs = MeetingMinuteChunk.objects.select_related("committee")
        qs = filter_by_meeting_date(qs, "meeting_date", date_from, date_to)
        qs = _recap_order(qs, query_vector, date_from, date_to)
        rows = _search_queryset(qs, query_vector, per_source)
        for row in rows:
            hits.append(
                RetrieveHit(
                    source=SOURCE_MINUTES,
                    text=row.text,
                    citation=_pdf_citation(row, "minutes"),
                    score=_hit_score(row),
                    meeting_date=row.meeting_date,
                    committee=_committee_name(row),
                    row_id=row.pk,
                    page_number=row.page_number,
                )
            )

    if SOURCE_AGENDAS in wanted:
        qs = AgendaChunk.objects.select_related("committee")
        qs = filter_by_meeting_date(qs, "meeting_date", date_from, date_to)
        qs = _recap_order(qs, query_vector, date_from, date_to)
        rows = _search_queryset(qs, query_vector, per_source)
        for row in rows:
            hits.append(
                RetrieveHit(
                    source=SOURCE_AGENDAS,
                    text=row.text,
                    citation=_pdf_citation(row, "agenda"),
                    score=_hit_score(row),
                    meeting_date=row.meeting_date,
                    committee=_committee_name(row),
                    row_id=row.pk,
                    page_number=row.page_number,
                )
            )

    if query_vector is None:
        hits.sort(key=lambda hit: hit.meeting_date, reverse=True)
    else:
        hits.sort(key=lambda hit: hit.score, reverse=True)

    terms = chat_search_needles(keyword_text or "") if keyword_text else []
    if terms:
        keyword_hits = _keyword_retrieve(
            terms,
            wanted=wanted,
            per_source=per_source,
            date_from=date_from,
            date_to=date_to,
        )
        hits = _merge_retrieve_hits(hits, keyword_hits, k=k)
    if keyword_text and SOURCE_ARTICLES in wanted:
        subject = chat_subject(keyword_text)
        typesense_hits = _typesense_article_retrieve(
            subject,
            limit=min(12, per_source),
        )
        if typesense_hits:
            hits = _merge_retrieve_hits(hits, typesense_hits, k=k)
    hits = hits[:k]

    return attach_articles(hits)


def attach_articles(hits: list[RetrieveHit]) -> list[RetrieveHit]:
    """Copy the latest published article slug/title onto hits that share a video."""
    youtube_ids = sorted({hit.youtube_id for hit in hits if hit.youtube_id})
    if not youtube_ids:
        return hits
    latest: dict[str, tuple[str, str]] = {}
    rows = (
        Article.objects.filter(youtube_id__in=youtube_ids)
        .exclude(slug="")
        .order_by("-published_at", "-id")
        .values_list("youtube_id", "slug", "title")
    )
    for youtube_id, slug, title in rows:
        key = (youtube_id or "").strip()
        if not key or key in latest:
            continue
        latest[key] = ((slug or "").strip(), (title or "").strip())
    attached: list[RetrieveHit] = []
    for hit in hits:
        if hit.article_slug:
            attached.append(hit)
            continue
        slug, title = latest.get(hit.youtube_id, ("", ""))
        if slug:
            attached.append(replace(hit, article_slug=slug, article_title=title))
        else:
            attached.append(hit)
    return attached


def _transcript_youtube_for_day(day: date, answer: str) -> Transcript | None:
    """Pick a video for a calendar day; prefer City Council if the answer says council."""
    padded = f"{day.month:02d}-{day.day:02d}-{day.year}"
    unpadded = f"{day.month}-{day.day}-{day.year}"
    rows = list(
        Transcript.objects.filter(meeting_date__in=(padded, unpadded))
        .exclude(youtube_id="")
        .select_related("category")
    )
    if not rows:
        return None
    if re.search(r"\bcouncil\b", answer, re.I):
        for row in rows:
            name = (
                row.category.name if row.category_id and row.category else ""
            ).lower()
            if "council" in name and "school" not in name:
                return row
    return rows[0]


def attach_mentioned_meetings(text: str, hits: list[RetrieveHit]) -> list[RetrieveHit]:
    """If the answer names a meeting day we didn't retrieve, attach that video.

    Uses the latest year already in the hits when the prose date has no year.
    Prefers a City Council transcript when the answer says "council".
    """
    years = [
        parsed.year
        for hit in hits
        if (parsed := parse_stored_meeting_date(hit.meeting_date))
    ]
    default_year = max(years) if years else date.today().year
    have = {
        parsed
        for hit in hits
        if hit.youtube_id and (parsed := parse_stored_meeting_date(hit.meeting_date))
    }
    extra: list[RetrieveHit] = []
    for day in prose_calendar_days(text, default_year):
        if day in have:
            continue
        row = _transcript_youtube_for_day(day, text)
        if row is None:
            continue
        extra.append(
            RetrieveHit(
                source=SOURCE_ANCHORS,
                text="",
                citation=(row.video_title or "").strip(),
                score=0.0,
                meeting_date=row.meeting_date
                or f"{day.month:02d}-{day.day:02d}-{day.year}",
                committee=category_name(row),
                row_id=row.pk,
                youtube_id=row.youtube_id,
            )
        )
        have.add(day)
    return hits + extra


def unique_article_links(hits: list[RetrieveHit]) -> list[tuple[str, str]]:
    """Deduped (slug, title) pairs in hit order, for related-coverage lists."""
    links: list[tuple[str, str]] = []
    seen: set[str] = set()
    for hit in hits:
        slug = (hit.article_slug or "").strip().strip("/")
        if not slug or slug in seen:
            continue
        seen.add(slug)
        title = (hit.article_title or "").strip() or slug
        links.append((slug, title))
    return links


def answer_from_hits(question: str, hits: list[RetrieveHit]) -> str:
    """Stitch the first six facts into prose when the writer LLM is unavailable."""
    if not hits:
        return "Nothing in the meeting records matched that question."
    sentences: list[str] = []
    for hit in hits[:6]:
        fact = _plain_fact(hit.text)
        if len(fact) > 420:
            fact = fact[:417].rstrip() + "…"
        when = " ".join(part for part in (hit.meeting_date, hit.committee) if part)
        href = youtube_watch_url(hit.youtube_id, hit.timestamp_seconds)
        stamp = ""
        if href and hit.timestamp and hit.timestamp_seconds is not None:
            stamp = f" [{hit.timestamp}]({href})"
        if when and stamp:
            sentences.append(f"On {when},{stamp} {fact}")
        elif when:
            sentences.append(f"On {when}, {fact}")
        elif stamp:
            sentences.append(f"{fact}{stamp}")
        else:
            sentences.append(fact)
    return (
        " ".join(sentences)
        if sentences
        else "Nothing in the meeting records matched that question."
    )
