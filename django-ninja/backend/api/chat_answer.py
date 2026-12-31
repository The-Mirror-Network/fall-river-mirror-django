"""Write a chat answer from retrieved civic records."""

from __future__ import annotations

import logging
import os
import re

from dataclasses import dataclass
from datetime import datetime

from api.chat_plan import QueryPlan, _LINK_FOLLOWUP_RE, local_today
from api.rag_constants import (
    CHAT_HISTORY_TURN_CHARS,
    CHAT_HISTORY_TURNS,
    CHAT_RECORD_TEXT_CHARS,
    CHAT_WRITER_HITS,
)
from api.retrieve import (
    RetrieveHit,
    answer_from_hits,
    document_preview_url,
    hit_day,
    hits_match_topic,
    record_excerpt_for_question,
    youtube_watch_url,
)

logger = logging.getLogger(__name__)

_ANCHOR_WORD = re.compile(r"\banchors?\b", re.IGNORECASE)
_DENIAL_RE = re.compile(
    r"\b(?:"
    r"no references to|no coverage of|contain no references|contain no coverage|"
    r"nothing in the .{0,48}records mentions|no record of|"
    r"nothing in the meeting records|records contain no|records have no|"
    r"do not (?:mention|address|cover|discuss)|does not (?:mention|address|cover|discuss)|"
    r"lack(?:s|ed)? (?:any )?(?:coverage|records|references)"
    r")\b",
    re.IGNORECASE,
)
GEMINI_CONTEXT_WINDOW = 1_000_000
XAI_CONTEXT_WINDOW = 256_000
_WRITER_UNAVAILABLE = (
    "The answer writer is temporarily unavailable. "
    "Browse the related records below, or try again in a moment."
)


@dataclass(frozen=True)
class WrittenAnswer:
    text: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    context_window: int = XAI_CONTEXT_WINDOW


def _usage(llm=None) -> dict[str, int]:
    raw = getattr(llm, "usage_total", None) or {}
    return {
        "prompt_tokens": int(raw.get("prompt") or 0),
        "output_tokens": int(raw.get("output") or 0),
        "total_tokens": int(raw.get("total") or 0),
    }


def _context_window_for(llm) -> int:
    provider = getattr(getattr(llm, "provider", None), "value", "")
    if provider == "gemini":
        return GEMINI_CONTEXT_WINDOW
    return XAI_CONTEXT_WINDOW


def _written(text: str, llm=None) -> WrittenAnswer:
    tokens = _usage(llm)
    return WrittenAnswer(text=text, context_window=_context_window_for(llm), **tokens)


def _writer_model(provider, model_name: str):
    from app.data.enum_classes import GeminiModel, PROVIDER_TO_MODEL_ENUM, XaiModel

    enum_cls = PROVIDER_TO_MODEL_ENUM[provider]
    if model_name:
        return enum_cls(model_name)
    if provider.value == "gemini":
        return GeminiModel.GEMINI_2_5_PRO
    return XaiModel.GROK_4_3


def _chat_writer_candidates():
    from app.agent_kit.utility_classes.llm_text_query import LLMTextQuery
    from app.data.enum_classes import TextLLMProvider

    provider_name = (os.environ.get("CHAT_WRITER_PROVIDER") or "xai").strip().lower()
    model_name = (os.environ.get("CHAT_WRITER_MODEL") or "").strip()
    try:
        primary_provider = TextLLMProvider(provider_name)
    except ValueError:
        logger.warning("Unknown CHAT_WRITER_PROVIDER=%r; using xai", provider_name)
        primary_provider = TextLLMProvider.XAI
        model_name = ""

    primary = LLMTextQuery(
        provider=primary_provider,
        model=_writer_model(primary_provider, model_name),
    )
    candidates = [primary]
    if primary_provider is not TextLLMProvider.XAI:
        candidates.append(
            LLMTextQuery(
                provider=TextLLMProvider.XAI,
                model=_writer_model(TextLLMProvider.XAI, ""),
            )
        )
    return candidates


def _invoke_chat_writer(system: str, user: str):
    from fastapi.responses import JSONResponse

    configured = (os.environ.get("CHAT_WRITER_PROVIDER") or "xai").strip().lower()
    for llm in _chat_writer_candidates():
        for attempt in range(2):
            try:
                raw = llm.get_raw_response(system, user)
            except Exception:
                logger.exception(
                    "chat writer failed provider=%s model=%s attempt=%s",
                    llm.provider.value,
                    llm.model_id,
                    attempt + 1,
                )
                continue
            if isinstance(raw, JSONResponse):
                logger.warning(
                    "chat writer returned error provider=%s model=%s attempt=%s",
                    llm.provider.value,
                    llm.model_id,
                    attempt + 1,
                )
                continue
            text = str(raw or "").strip()
            if text:
                if llm.provider.value != configured:
                    logger.info(
                        "chat writer fell back to provider=%s model=%s",
                        llm.provider.value,
                        llm.model_id,
                    )
                return text, llm
    return None, None


def _wants_item_list(question: str) -> bool:
    """The reader asked for items written out, not a paragraph summary."""
    q = question or ""
    if re.search(r"\b(list|numbered)\b", q, re.IGNORECASE):
        return True
    return bool(
        re.search(r"\b\d{1,3}\b", q)
        and re.search(r"\b(recent|latest|newest)\b", q, re.IGNORECASE)
    )


def _list_limit(question: str) -> int:
    match = re.search(r"\b(\d{1,3})\b", question or "")
    if not match:
        return 20
    return max(1, min(int(match.group(1)), 50))


def _writer_hits(hits: list[RetrieveHit], question: str = "") -> list[RetrieveHit]:
    """Top matches for the LLM; retrieve may return more for related links."""
    if _wants_item_list(question):
        ordered = sorted(hits, key=lambda hit: hit_day(hit.meeting_date), reverse=True)
        return ordered[: _list_limit(question)]
    ordered = sorted(hits, key=lambda hit: hit.score, reverse=True)
    return ordered[:CHAT_WRITER_HITS]


def _pretty_meeting_date(raw: str) -> str:
    text = (raw or "").strip()
    for fmt in ("%m-%d-%Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            day = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return f"{day.strftime('%B')} {day.day}, {day.year}"
    return text


def _window_has_meetings(plan: QueryPlan) -> bool:
    from api.meeting_dates import filter_by_meeting_date
    from api.models import Anchor

    if plan.date_from is None and plan.date_to is None:
        return False
    return filter_by_meeting_date(
        Anchor.objects.all(),
        "transcript__meeting_date",
        plan.date_from,
        plan.date_to,
    ).exists()


def _window_label(plan: QueryPlan) -> str:
    if plan.date_from and plan.date_to:
        if plan.date_from == plan.date_to:
            return plan.date_from.isoformat()
        return f"{plan.date_from.isoformat()} through {plan.date_to.isoformat()}"
    return ""


def _latest_meeting_label() -> str:
    from api.meeting_dates import meeting_date_annotation
    from api.models import Anchor

    today = local_today()
    row = (
        Anchor.objects.select_related("transcript", "transcript__category")
        .annotate(d=meeting_date_annotation("transcript__meeting_date"))
        .filter(d__isnull=False, d__lte=today)
        .order_by("-d")
        .first()
    )
    if row is None or row.transcript_id is None:
        return ""
    committee = ""
    if row.transcript.category_id and row.transcript.category:
        committee = row.transcript.category.name
    date_text = (row.transcript.meeting_date or "").strip()
    return " ".join(part for part in (date_text, committee) if part)


def write_answer(question: str, plan: QueryPlan, hits: list[RetrieveHit], history=None) -> WrittenAnswer:
    window = _window_label(plan)
    if not hits:
        if window:
            if _window_has_meetings(plan):
                return _written(
                    _scrub(
                        f"Nothing in the meeting records for {window} matched that question."
                    )
                )
            latest = _latest_meeting_label()
            extra = f" The most recent meeting on file is {latest}." if latest else ""
            return _written(_scrub(f"No Fall River meeting records for {window}.{extra}"))
        return _written(_scrub(answer_from_hits(question, hits)))

    chosen = _writer_hits(hits, question)
    records = []
    for hit in chosen:
        href = youtube_watch_url(hit.youtube_id, hit.timestamp_seconds)
        records.append(
            {
                "meeting_date": hit.meeting_date,
                "meeting_label": _pretty_meeting_date(hit.meeting_date),
                "committee": hit.committee,
                "timestamp": hit.timestamp,
                "watch_url": href,
                "article_title": hit.article_title,
                "article_url": f"/articles/{hit.article_slug}/" if hit.article_slug else "",
                "document_url": document_preview_url(hit.source, hit.row_id, hit.page_number),
                "text": record_excerpt_for_question(
                    hit.text,
                    question,
                    extra=plan.search_text,
                    max_chars=CHAT_RECORD_TEXT_CHARS,
                ),
            }
        )
    list_mode = _wants_item_list(question)
    link_mode = bool(_LINK_FOLLOWUP_RE.match(question.strip()))
    shape = (
        "Write a numbered Markdown list, newest meeting_date first, one item per record. "
        if list_mode
        else "Prose paragraphs only. "
    )
    system = (
        "You are the Fall River Mirror records desk. Write a newspaper-style "
        "answer using ONLY the JSON records. "
        + shape
        + "Never use the words anchor, anchors, vector, embedding, index, "
        "citation, or source. Do not list video ids or JSON. "
        + ("" if list_mode else "Do not list records. ")
        + "Include a clock time ONLY when that record has a watch_url AND a "
        "timestamp AND you explain what happened at that moment in the same sentence. "
        "Write each time as a Markdown link whose visible text is the clock "
        "time and whose URL is that record's watch_url. "
        "Example: At [21:30](https://www.youtube.com/watch?v=abc&t=1290s), "
        "the superintendent defended the original request. "
        "If a record has watch_url but no timestamp, link the meeting_label "
        "instead: On [June 24, 2026](https://www.youtube.com/watch?v=abc), "
        "the council adopted the resolution. "
        "If you cannot explain the moment and there is no meeting_label to link, "
        "omit the time entirely. "
        "When a record has document_url and you cite that file, link the meeting_label "
        "to document_url, for example [October 13, 2026](/documents/preview/?kind=minutes&id=1&page=2). "
        "When a record has article_url and you used that story, put "
        "[article_title](article_url) immediately after the sentence that uses it. "
        "Never paste article_title as plain text without the Markdown link. "
        "Do not repeat article headlines in the answer; related Mirror stories "
        "appear below the text automatically. "
        "Do not add a related-coverage roundup of other headlines. "
        "When the records do not show the exact event asked about, say that "
        "in one sentence, then say what those records do show about the same "
        "person or subject. Example: there is no record of a visit, but the "
        "records show he signed a holiday into law and a proclamation in his "
        "name was read at a local ceremony. Do not stop after the denial when "
        "Records is non-empty. "
        "Do not mention a hearing year unless a record's meeting_date is that year. "
        "A later record saying an agreement last dated to 2017 is not a 2017 meeting. "
        "Never say the records lack a specified time window. "
        + (
            "The user asked for a list. Each item is one sentence naming the body, "
            "the date, and what was voted or decided. If fewer records were provided "
            "than they asked for, list those records and say how many are in the files "
            "you were given. Do not replace the list with a summary paragraph. "
            "Do not say this is not a complete census. "
            if list_mode
            else
            "If asked how many or in total, count distinct meetings or complaint "
            "incidents in the JSON (and prior turns) and say it is from the Mirror's "
            "records, not a complete census. A request for links is not a count. "
            "Keep it under 400 words. "
        )
        + (
            "The user wants the link to the records from the prior turn. "
            "Use each record's article_url as [article_title](article_url), "
            "document_url as a Markdown link on the meeting_label when set, "
            "and when watch_url is set, the meeting_label or timestamp as a Markdown "
            "link to that watch_url. Do not describe a different meeting or subject "
            "that merely contains the word link. "
            if link_mode
            else ""
        )
        + "If the user is only greeting or asking what you are doing, do not "
        "summarize records. "
        "When Records is a non-empty JSON array, use the rows. A denial of the "
        "exact event still has to be followed by the related facts in those rows. "
        "Treat stylized spellings as the same name (SnoOwl, Sno Owl). "
        "Do not invent votes, names, or dates."
        + ("" if list_mode else "")
    )
    prior = []
    for turn in list(history or [])[-CHAT_HISTORY_TURNS:]:
        if isinstance(turn, dict):
            role = str(turn.get("role") or "")
            text = str(turn.get("text") or "")
        else:
            role = str(getattr(turn, "role", "") or "")
            text = str(getattr(turn, "text", "") or "")
        if role and text.strip():
            prior.append({"role": role, "text": text.strip()[:CHAT_HISTORY_TURN_CHARS]})
    user = (
        f"Question: {question}\n"
        f"Resolved window: {window or 'all records on file (no calendar filter)'}\n"
        f"Topic: {plan.topic or 'none'}\n"
        f"Prior turns: {prior}\n"
        f"Records: {records}"
    )
    text, llm = _invoke_chat_writer(system, user)
    if (
        text
        and _bare_denial(text)
        and hits_match_topic(
            chosen, question, search_text=plan.search_text
        )
    ):
        logger.warning(
            "chat writer denied coverage despite matching hits; using extractive fallback"
        )
        text = answer_from_hits(question, chosen)
    if text:
        return _written(_scrub(text, hits), llm)
    return _written(_scrub(_WRITER_UNAVAILABLE))


def _bare_denial(text: str) -> bool:
    """A one-line 'nothing matched' with no follow-up about what the records show."""
    if not _DENIAL_RE.search(text or ""):
        return False
    sentences = [part for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part]
    return len(sentences) < 2


def _strip_plain_article_titles(text: str, hits: list[RetrieveHit]) -> str:
    """Remove headlines the writer pasted as plain text (not Markdown links)."""
    titles = sorted(
        {(hit.article_title or "").strip() for hit in hits if (hit.article_title or "").strip()},
        key=len,
        reverse=True,
    )
    cleaned = text
    for title in titles:
        if len(title) < 12:
            continue
        cleaned = re.sub(
            rf"^\s*{re.escape(title)}\s*$",
            "",
            cleaned,
            flags=re.IGNORECASE | re.MULTILINE,
        )
        cleaned = re.sub(
            rf"\bAt\s+(?:\d{{1,2}}:\d{{2}}(?::\d{{2}})?)\s*{re.escape(title)}",
            "At that meeting,",
            cleaned,
            flags=re.IGNORECASE,
        )
        pattern = re.compile(
            r"(?<!\[)" + re.escape(title) + r"(?!\]\([^)]*\))",
            re.IGNORECASE,
        )
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(
        r"\bAt\s+\d{1,2}:\d{2}(?::\d{2})?\s*,\s*",
        "At that meeting, ",
        cleaned,
    )
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r" +([.!?])", r"\1", cleaned)
    cleaned = re.sub(r"([.!?]){2,}", r"\1", cleaned)
    return cleaned.strip()


def _trim_trailing_article_dump(text: str, hits: list[RetrieveHit]) -> str:
    """Drop a second headline pasted as plain text after the main answer."""
    titles = sorted(
        {(hit.article_title or "").strip() for hit in hits if (hit.article_title or "").strip()},
        key=len,
        reverse=True,
    )
    for title in titles:
        if len(title) < 12:
            continue
        for match in re.finditer(re.escape(title), text, flags=re.IGNORECASE):
            start = match.start()
            if start > 0 and text[start - 1] == "[":
                continue
            prefix = text[:start].rstrip()
            if prefix and prefix[-1] in ".!?":
                return prefix
    return text


def _scrub(text: str, hits: list[RetrieveHit] | None = None) -> str:
    cleaned = _ANCHOR_WORD.sub("records", text).strip()
    if hits:
        cleaned = _strip_plain_article_titles(cleaned, hits)
        cleaned = _trim_trailing_article_dump(cleaned, hits)
    return cleaned
