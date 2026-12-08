"""Storyline read/write helpers for API and MCP."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Sequence

from django.db.models import Prefetch, Q
from django.utils import timezone

from api.models import (
    Anchor,
    AnchorStorylineState,
    Article,
    Storyline,
    StorylineAnchor,
    StorylineChapter,
    StorylineEvent,
    StorylineLink,
)
from api.models.storyline import COMIC_SENSITIVITY_SKIP, SENSITIVITY_TAG_SET
from app.agent_kit.agents.storyline_desk.lifecycle import (
    attach_anchor,
    create_storyline,
    detach_anchor,
    log_event,
    recompute_centroid,
    set_status,
)
from app.agent_kit.agents.storyline_desk.links import (
    link_storylines,
    merge_storylines,
    split_storyline,
)


class StorylineError(Exception):
    def __init__(self, message: str, status: int = 400):
        self.status = status
        super().__init__(message)


def _parse_date(raw: str | None) -> date | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _normalize_status_list(raw: str | None) -> list[str] | None:
    if raw is None or str(raw).strip() == "":
        return None
    allowed = {c.value for c in Storyline.Status}
    out: list[str] = []
    for part in str(raw).split(","):
        value = part.strip().lower()
        if value in allowed and value not in out:
            out.append(value)
    return out


def _parse_sensitivity_filter(raw: str | None) -> tuple[str | None, list[str]]:
    """Return (mode, tags). mode is 'exclude', 'include', or None."""
    text = (raw or "").strip()
    if not text:
        return None, []
    mode = "include"
    body = text
    if text.startswith("exclude:"):
        mode = "exclude"
        body = text[len("exclude:") :]
    elif text.startswith("include:"):
        mode = "include"
        body = text[len("include:") :]
    tags = [t.strip() for t in body.split(",") if t.strip() in SENSITIVITY_TAG_SET]
    return mode, tags


def storyline_summary_dict(storyline: Storyline) -> dict[str, Any]:
    return {
        "id": storyline.pk,
        "slug": storyline.slug,
        "title": storyline.title,
        "question": storyline.question,
        "status": storyline.status,
        "current_chapter": storyline.current_chapter,
        "first_anchor_date": (
            storyline.first_anchor_date.isoformat()
            if storyline.first_anchor_date
            else None
        ),
        "last_anchor_date": (
            storyline.last_anchor_date.isoformat()
            if storyline.last_anchor_date
            else None
        ),
        "sensitivity_tags": list(storyline.sensitivity_tags or []),
    }


def storyline_detail_dict(storyline: Storyline) -> dict[str, Any]:
    payload = storyline_summary_dict(storyline)
    payload.update(
        {
            "summary": storyline.summary,
            "cast": list(storyline.cast or []),
            "status_reason": storyline.status_reason,
            "locked_fields": list(storyline.locked_fields or []),
            "created_by": storyline.created_by,
            "merged_into_id": storyline.merged_into_id,
            "chapters": [
                {
                    "number": c.number,
                    "title": c.title,
                    "opened_on": c.opened_on.isoformat() if c.opened_on else None,
                    "closed_on": c.closed_on.isoformat() if c.closed_on else None,
                    "opening_reason": c.opening_reason,
                    "closing_reason": c.closing_reason,
                }
                for c in storyline.chapters.all()
            ],
        }
    )
    return payload


def list_storylines(
    *,
    status: str | None = None,
    sensitivity: str | None = None,
    since: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    qs = Storyline.objects.exclude(status=Storyline.Status.MERGED)
    statuses = _normalize_status_list(status)
    if statuses:
        qs = qs.filter(status__in=statuses)
    since_date = _parse_date(since)
    if since_date is not None:
        qs = qs.filter(last_anchor_date__gte=since_date)
    mode, tags = _parse_sensitivity_filter(sensitivity)
    rows = list(qs.order_by("-last_anchor_date", "-id")[: max(1, min(limit, 200))])
    if mode and tags:
        filtered: list[Storyline] = []
        for row in rows:
            row_tags = set(row.sensitivity_tags or [])
            if mode == "exclude" and row_tags & set(tags):
                continue
            if mode == "include" and not (row_tags & set(tags)):
                continue
            filtered.append(row)
        rows = filtered
    return [storyline_summary_dict(row) for row in rows]


def get_storyline(storyline_id: int) -> dict[str, Any]:
    storyline = (
        Storyline.objects.prefetch_related("chapters")
        .filter(pk=storyline_id)
        .first()
    )
    if storyline is None:
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)
    return storyline_detail_dict(storyline)


def _anchor_timeline_row(link: StorylineAnchor) -> dict[str, Any]:
    a = link.anchor
    meeting = ""
    committee = ""
    youtube_id = ""
    if a.transcript_id and a.transcript:
        meeting = (a.transcript.meeting_date or "").strip()
        youtube_id = a.transcript.youtube_id or ""
        category = getattr(a.transcript, "category", None)
        if category is not None:
            committee = (getattr(category, "name", None) or "").strip()
    return {
        "anchor_id": a.pk,
        "meeting_date": (
            link.meeting_date.isoformat()
            if link.meeting_date
            else (meeting or None)
        ),
        "committee": committee,
        "headline": a.anchor_headline or "",
        "text": a.anchor_text or "",
        "chapter_number": link.chapter_number,
        "relation": link.relation,
        "has_official_vote": bool(a.has_official_vote),
        "caveat": a.fact_check_note or "",
        "youtube_id": youtube_id,
        "timestamp_seconds": a.timestamp_seconds,
        "is_active": link.is_active,
        "duplicate_of": link.duplicate_of_id,
    }


def get_storyline_timeline(
    storyline_id: int, *, include_linked: bool = True
) -> dict[str, Any]:
    storyline = (
        Storyline.objects.prefetch_related("chapters")
        .filter(pk=storyline_id)
        .first()
    )
    if storyline is None:
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)

    storyline_ids = {storyline.pk}
    links_out: list[dict[str, Any]] = []
    if include_linked:
        link_rows = StorylineLink.objects.filter(
            Q(from_storyline=storyline) | Q(to_storyline=storyline)
        )
        for link in link_rows:
            links_out.append(
                {
                    "from_storyline_id": link.from_storyline_id,
                    "to_storyline_id": link.to_storyline_id,
                    "kind": link.kind,
                    "reason": link.reason,
                }
            )
            storyline_ids.add(link.from_storyline_id)
            storyline_ids.add(link.to_storyline_id)
        # Merged-away into this survivor.
        for other in Storyline.objects.filter(merged_into=storyline):
            storyline_ids.add(other.pk)

    anchor_links = (
        StorylineAnchor.objects.filter(
            storyline_id__in=storyline_ids, is_active=True
        )
        .select_related(
            "anchor",
            "anchor__transcript",
            "anchor__transcript__category",
        )
        .order_by("meeting_date", "id")
    )
    events = (
        StorylineEvent.objects.filter(storyline_id__in=storyline_ids)
        .order_by("created_at", "id")
    )
    return {
        "storyline": storyline_detail_dict(storyline),
        "anchors": [_anchor_timeline_row(link) for link in anchor_links],
        "events": [
            {
                "id": e.pk,
                "storyline_id": e.storyline_id,
                "kind": e.kind,
                "chapter_number": e.chapter_number,
                "anchor_id": e.anchor_id,
                "related_storyline_id": e.related_storyline_id,
                "reason": e.reason,
                "actor": e.actor,
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "payload": e.payload or {},
            }
            for e in events
        ],
        "links": links_out,
    }


def get_storyline_events(storyline_id: int) -> list[dict[str, Any]]:
    if not Storyline.objects.filter(pk=storyline_id).exists():
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)
    events = StorylineEvent.objects.filter(storyline_id=storyline_id).order_by(
        "created_at", "id"
    )
    return [
        {
            "id": e.pk,
            "kind": e.kind,
            "chapter_number": e.chapter_number,
            "anchor_id": e.anchor_id,
            "related_storyline_id": e.related_storyline_id,
            "reason": e.reason,
            "actor": e.actor,
            "created_at": e.created_at.isoformat() if e.created_at else None,
            "payload": e.payload or {},
        }
        for e in events
    ]


def _actor_label(actor: str | None) -> str:
    label = (actor or "").strip()
    if not label:
        return "manual:unknown"
    if label.startswith("manual:") or label.startswith("desk"):
        return label
    return f"manual:{label}"


def set_storyline_status(
    storyline_id: int,
    *,
    status: str,
    reason: str,
    actor: str | None = None,
) -> dict[str, Any]:
    storyline = Storyline.objects.filter(pk=storyline_id).first()
    if storyline is None:
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)
    if status not in {
        Storyline.Status.OPEN,
        Storyline.Status.RESOLVED,
        Storyline.Status.DORMANT,
    }:
        raise StorylineError("status must be open, resolved, or dormant")
    cleaned = (reason or "").strip()
    if not cleaned:
        raise StorylineError("reason is required")
    actor_label = _actor_label(actor)
    new_chapter = (
        status == Storyline.Status.OPEN
        and storyline.status == Storyline.Status.RESOLVED
    )
    # Lock the status field after manual edit.
    locked = list(storyline.locked_fields or [])
    if "status" not in locked:
        locked.append("status")
        storyline.locked_fields = locked
        storyline.save(update_fields=["locked_fields", "updated_at"])
    set_status(
        storyline,
        status,
        reason=cleaned,
        actor=actor_label,
        new_chapter=new_chapter,
    )
    return storyline_detail_dict(storyline)


def merge_storylines_api(
    *,
    survivor_id: int,
    merged_ids: Sequence[int],
    reason: str,
    actor: str | None = None,
) -> dict[str, Any]:
    survivor = Storyline.objects.filter(pk=survivor_id).first()
    if survivor is None:
        raise StorylineError(f"No storyline with id {survivor_id}", status=404)
    cleaned = (reason or "").strip()
    if not cleaned:
        raise StorylineError("reason is required")
    others = list(
        Storyline.objects.filter(pk__in=list(merged_ids)).exclude(pk=survivor_id)
    )
    if not others:
        raise StorylineError("merged_ids must include at least one other storyline")
    merge_storylines(
        survivor,
        others,
        reason=cleaned,
        actor=_actor_label(actor),
        created_by=StorylineLink.CreatedBy.MANUAL,
    )
    return storyline_detail_dict(survivor)


def split_storyline_api(
    storyline_id: int,
    *,
    anchor_ids: Sequence[int],
    title: str,
    question: str,
    reason: str,
    actor: str | None = None,
) -> dict[str, Any]:
    source = Storyline.objects.filter(pk=storyline_id).first()
    if source is None:
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)
    cleaned = (reason or "").strip()
    if not cleaned:
        raise StorylineError("reason is required")
    try:
        child = split_storyline(
            source,
            anchor_ids=anchor_ids,
            title=(title or "").strip() or "Split storyline",
            question=(question or "").strip() or source.question,
            reason=cleaned,
            actor=_actor_label(actor),
            created_by=Storyline.CreatedBy.MANUAL,
        )
    except ValueError as exc:
        raise StorylineError(str(exc)) from exc
    return storyline_detail_dict(child)


def link_storylines_api(
    storyline_id: int,
    *,
    to_id: int,
    kind: str,
    reason: str,
    actor: str | None = None,
) -> dict[str, Any]:
    source = Storyline.objects.filter(pk=storyline_id).first()
    target = Storyline.objects.filter(pk=to_id).first()
    if source is None:
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)
    if target is None:
        raise StorylineError(f"No storyline with id {to_id}", status=404)
    if kind not in {
        StorylineLink.Kind.PARENT_CHILD,
        StorylineLink.Kind.SPLIT,
        StorylineLink.Kind.MERGE,
    }:
        raise StorylineError("kind must be parent_child, split, or merge")
    cleaned = (reason or "").strip()
    if not cleaned:
        raise StorylineError("reason is required")
    link = link_storylines(
        source,
        target,
        kind=kind,
        reason=cleaned,
        created_by=StorylineLink.CreatedBy.MANUAL,
        actor=_actor_label(actor),
    )
    return {
        "from_storyline_id": link.from_storyline_id,
        "to_storyline_id": link.to_storyline_id,
        "kind": link.kind,
        "reason": link.reason,
    }


def retag_storyline(
    storyline_id: int,
    *,
    sensitivity_tags: Sequence[str],
    reason: str,
    actor: str | None = None,
) -> dict[str, Any]:
    storyline = Storyline.objects.filter(pk=storyline_id).first()
    if storyline is None:
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)
    cleaned = (reason or "").strip()
    if not cleaned:
        raise StorylineError("reason is required")
    new_tags = [
        t for t in sensitivity_tags if isinstance(t, str) and t in SENSITIVITY_TAG_SET
    ]
    old = list(storyline.sensitivity_tags or [])
    actor_label = _actor_label(actor)
    for tag in set(old) - set(new_tags):
        log_event(
            storyline,
            StorylineEvent.Kind.TAG_REMOVED,
            reason=cleaned,
            actor=actor_label,
            payload={"tag": tag},
        )
    for tag in set(new_tags) - set(old):
        log_event(
            storyline,
            StorylineEvent.Kind.TAG_ADDED,
            reason=cleaned,
            actor=actor_label,
            payload={"tag": tag},
        )
    log_event(
        storyline,
        StorylineEvent.Kind.RETAGGED,
        reason=cleaned,
        actor=actor_label,
        payload={"before": old, "after": new_tags},
    )
    locked = list(storyline.locked_fields or [])
    if "sensitivity_tags" not in locked:
        locked.append("sensitivity_tags")
    storyline.sensitivity_tags = new_tags
    storyline.locked_fields = locked
    storyline.save(
        update_fields=["sensitivity_tags", "locked_fields", "updated_at"]
    )
    return storyline_detail_dict(storyline)


def attach_anchors_api(
    storyline_id: int,
    *,
    anchor_ids: Sequence[int],
    chapter: int | None = None,
    reason: str,
    actor: str | None = None,
) -> dict[str, Any]:
    storyline = Storyline.objects.filter(pk=storyline_id).first()
    if storyline is None:
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)
    cleaned = (reason or "").strip()
    if not cleaned:
        raise StorylineError("reason is required")
    actor_label = _actor_label(actor)
    attached = 0
    for aid in anchor_ids:
        anchor = Anchor.objects.filter(pk=aid).first()
        if anchor is None:
            continue
        from api.meeting_dates import parse_stored_meeting_date

        meeting = None
        if anchor.transcript_id and anchor.transcript:
            meeting = parse_stored_meeting_date(anchor.transcript.meeting_date or "")
        attach_anchor(
            storyline,
            anchor,
            chapter_number=chapter or storyline.current_chapter,
            meeting_date=meeting,
            attached_by=StorylineAnchor.AttachedBy.MANUAL,
            note=cleaned,
            actor=actor_label,
        )
        AnchorStorylineState.objects.update_or_create(
            anchor=anchor,
            defaults={
                "state": AnchorStorylineState.State.ASSIGNED,
                "processed_at": timezone.now(),
                "note": cleaned,
            },
        )
        attached += 1
    return {"storyline_id": storyline.pk, "attached": attached}


def detach_anchor_api(
    storyline_id: int,
    anchor_id: int,
    *,
    reason: str,
    actor: str | None = None,
) -> dict[str, Any]:
    storyline = Storyline.objects.filter(pk=storyline_id).first()
    if storyline is None:
        raise StorylineError(f"No storyline with id {storyline_id}", status=404)
    cleaned = (reason or "").strip()
    if not cleaned:
        raise StorylineError("reason is required")
    anchor = Anchor.objects.filter(pk=anchor_id).first()
    if anchor is None:
        raise StorylineError(f"No anchor with id {anchor_id}", status=404)
    ok = detach_anchor(
        storyline,
        anchor,
        reason=cleaned,
        actor=_actor_label(actor),
    )
    if not ok:
        raise StorylineError("Anchor is not actively linked to this storyline", status=404)
    return {"storyline_id": storyline.pk, "detached_anchor_id": anchor_id}


def create_storyline_api(
    *,
    anchor_ids: Sequence[int],
    title: str,
    question: str,
    actor: str | None = None,
) -> dict[str, Any]:
    anchors = list(Anchor.objects.filter(pk__in=list(anchor_ids)).select_related("transcript"))
    if len(anchors) < 1:
        raise StorylineError("anchor_ids requires at least one anchor")
    from api.meeting_dates import parse_stored_meeting_date

    founding = []
    for index, anchor in enumerate(anchors):
        meeting = None
        if anchor.transcript_id and anchor.transcript:
            meeting = parse_stored_meeting_date(anchor.transcript.meeting_date or "")
        founding.append(
            (
                anchor,
                meeting,
                (
                    StorylineAnchor.Relation.OPENS
                    if index == 0
                    else StorylineAnchor.Relation.CONTINUES
                ),
            )
        )
    storyline = create_storyline(
        title=(title or "").strip() or "Manual storyline",
        question=(question or "").strip() or "Open question?",
        anchors=founding,
        created_by=Storyline.CreatedBy.MANUAL,
        actor=_actor_label(actor),
    )
    for anchor in anchors:
        AnchorStorylineState.objects.update_or_create(
            anchor=anchor,
            defaults={
                "state": AnchorStorylineState.State.ASSIGNED,
                "processed_at": timezone.now(),
                "note": "manual create",
            },
        )
    return storyline_detail_dict(storyline)


def youtube_watch_url(youtube_id: str, timestamp_seconds: int | None) -> str | None:
    yid = (youtube_id or "").strip()
    if not yid:
        return None
    if timestamp_seconds is None:
        return f"https://www.youtube.com/watch?v={yid}"
    try:
        seconds = int(timestamp_seconds)
    except (TypeError, ValueError):
        return f"https://www.youtube.com/watch?v={yid}"
    if seconds < 0:
        return f"https://www.youtube.com/watch?v={yid}"
    return f"https://www.youtube.com/watch?v={yid}&t={seconds}s"


def _normalize_storyline_title(title: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in title or "")
    return " ".join(cleaned.split())


def _shares_title_phrase(left: list[str], right: list[str], length: int = 4) -> bool:
    if len(left) < length or len(right) < length:
        return False
    phrases = {
        " ".join(left[index : index + length]) for index in range(len(left) - length + 1)
    }
    return any(
        " ".join(right[index : index + length]) in phrases
        for index in range(len(right) - length + 1)
    )


def _mark_title_repeats(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flag titles a reader could confuse with another row in the same list."""
    norms = [_normalize_storyline_title(row.get("title") or "").split() for row in rows]
    counts: dict[str, int] = {}
    for tokens in norms:
        key = " ".join(tokens)
        if key:
            counts[key] = counts.get(key, 0) + 1
    marked: list[dict[str, Any]] = []
    for row, tokens in zip(rows, norms):
        key = " ".join(tokens)
        repeat = bool(key) and counts.get(key, 0) > 1
        if not repeat and tokens:
            repeat = any(
                other is not tokens and _shares_title_phrase(tokens, other)
                for other in norms
            )
        marked.append({**row, "repeat": repeat})
    return marked


def _meetings_by_storyline(storyline_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """One row per meeting date, in the order the storyline was heard."""
    links = (
        StorylineAnchor.objects.filter(storyline_id__in=storyline_ids, is_active=True)
        .select_related("anchor__transcript__category")
        .order_by("meeting_date", "id")
    )
    grouped: dict[int, list[dict[str, Any]]] = {}
    for link in links:
        meeting_date = link.meeting_date.isoformat() if link.meeting_date else None
        committee = ""
        transcript = getattr(link.anchor, "transcript", None)
        category = getattr(transcript, "category", None) if transcript is not None else None
        if category is not None:
            committee = (getattr(category, "name", None) or "").strip()
        posts = grouped.setdefault(link.storyline_id, [])
        if posts and posts[-1]["date"] == meeting_date:
            if committee and committee != posts[-1]["committee"]:
                posts[-1]["committee"] = ""
            continue
        posts.append({"date": meeting_date, "committee": committee})
    return grouped


def public_index() -> dict[str, Any]:
    """Slim public list for the homepage rail and the storyline archive."""
    storylines = list(
        Storyline.objects.exclude(status=Storyline.Status.MERGED).order_by(
            "-last_anchor_date", "-id"
        )
    )
    meetings = _meetings_by_storyline([storyline.pk for storyline in storylines])
    rows = [
        {
            "id": storyline.pk,
            "slug": storyline.slug,
            "title": storyline.title,
            "question": storyline.question,
            "status": storyline.status,
            "last_anchor_date": (
                storyline.last_anchor_date.isoformat()
                if storyline.last_anchor_date
                else None
            ),
            "meetings": meetings.get(storyline.pk, []),
        }
        for storyline in storylines
    ]
    return {"storylines": _mark_title_repeats(rows)}


def public_detail(slug: str) -> dict[str, Any] | None:
    """One public storyline, with the meetings that belong to it."""
    storyline = (
        Storyline.objects.exclude(status=Storyline.Status.MERGED)
        .filter(slug=(slug or "").strip())
        .first()
    )
    if storyline is None:
        return None
    links = (
        StorylineAnchor.objects.filter(storyline=storyline, is_active=True)
        .select_related(
            "anchor",
            "anchor__transcript",
            "anchor__transcript__category",
        )
        .order_by("meeting_date", "anchor_id", "id")
    )
    youtube_ids = [
        link.anchor.transcript_id
        for link in links
        if link.anchor_id and link.anchor.transcript_id
    ]
    articles_by_video: dict[str, dict[str, str]] = {}
    article_rows = (
        Article.objects.filter(youtube_id__in=youtube_ids, published_at__isnull=False)
        .order_by("published_at", "id")
        .values("youtube_id", "slug", "title")
    )
    for article in article_rows:
        articles_by_video[article["youtube_id"]] = {
            "slug": article["slug"],
            "title": (article["title"] or "").strip(),
        }
    filings = []
    for link in links:
        row = _anchor_timeline_row(link)
        article = articles_by_video.get(link.anchor.transcript_id or "")
        filings.append(
            {
                "meeting_date": row["meeting_date"],
                "committee": row["committee"],
                "headline": row["headline"],
                "text": row["text"],
                "article_slug": article["slug"] if article else None,
                "article_title": article["title"] if article else None,
            }
        )
    return {
        "id": storyline.pk,
        "slug": storyline.slug,
        "title": storyline.title,
        "question": storyline.question,
        "summary": storyline.summary,
        "status": storyline.status,
        "first_anchor_date": (
            storyline.first_anchor_date.isoformat()
            if storyline.first_anchor_date
            else None
        ),
        "last_anchor_date": (
            storyline.last_anchor_date.isoformat()
            if storyline.last_anchor_date
            else None
        ),
        "filings": filings,
    }


def public_timeline(
    *,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sensitivity: str | None = None,
) -> dict[str, Any]:
    """Unauthenticated Phase-2 timeline payload. Does not hide sensitivity tags (D21)."""
    qs = Storyline.objects.exclude(status=Storyline.Status.MERGED)
    statuses = _normalize_status_list(status) or [
        Storyline.Status.OPEN,
        Storyline.Status.DORMANT,
        Storyline.Status.RESOLVED,
    ]
    qs = qs.filter(status__in=statuses)
    from_d = _parse_date(date_from)
    to_d = _parse_date(date_to)
    if from_d is not None:
        qs = qs.filter(last_anchor_date__gte=from_d)
    if to_d is not None:
        qs = qs.filter(first_anchor_date__lte=to_d)

    mode, tags = _parse_sensitivity_filter(sensitivity)
    storylines = list(
        qs.prefetch_related("chapters").order_by("-last_anchor_date", "-id")[:200]
    )
    if mode == "include" and tags:
        storylines = [
            s for s in storylines if set(s.sensitivity_tags or []) & set(tags)
        ]
    # exclude mode is the optional reader filter; default is show all (D21).
    if mode == "exclude" and tags:
        storylines = [
            s
            for s in storylines
            if not (set(s.sensitivity_tags or []) & set(tags))
        ]

    ids = [s.pk for s in storylines]
    anchor_links = (
        StorylineAnchor.objects.filter(storyline_id__in=ids, is_active=True)
        .select_related(
            "anchor",
            "anchor__transcript",
            "anchor__transcript__category",
        )
        .order_by("meeting_date", "id")
    )
    anchors_by_story: dict[int, list[StorylineAnchor]] = {}
    for link in anchor_links:
        anchors_by_story.setdefault(link.storyline_id, []).append(link)

    marker_kinds = {
        StorylineEvent.Kind.RESOLVED,
        StorylineEvent.Kind.REOPENED,
        StorylineEvent.Kind.DORMANT,
        StorylineEvent.Kind.WOKEN,
    }
    events = StorylineEvent.objects.filter(
        storyline_id__in=ids, kind__in=marker_kinds
    ).select_related("anchor", "anchor__transcript")
    markers_by_story: dict[int, list[dict]] = {}
    for event in events:
        event_date = None
        if event.anchor_id and event.anchor and event.anchor.transcript_id:
            from api.meeting_dates import parse_stored_meeting_date

            event_date = parse_stored_meeting_date(
                event.anchor.transcript.meeting_date or ""
            )
        if event_date is None and event.created_at:
            event_date = event.created_at.date()
        markers_by_story.setdefault(event.storyline_id, []).append(
            {
                "kind": event.kind,
                "date": event_date.isoformat() if event_date else None,
                "chapter_number": event.chapter_number,
                "reason": event.reason,
            }
        )

    link_rows = StorylineLink.objects.filter(
        from_storyline_id__in=ids, to_storyline_id__in=ids
    )
    links = [
        {
            "from_storyline_id": link.from_storyline_id,
            "to_storyline_id": link.to_storyline_id,
            "kind": link.kind,
            "reason": link.reason,
        }
        for link in link_rows
    ]

    payload_storylines = []
    for storyline in storylines:
        anchors_out = []
        for link in anchors_by_story.get(storyline.pk, []):
            row = _anchor_timeline_row(link)
            video = None
            if row.get("youtube_id"):
                video = {
                    "youtube_id": row["youtube_id"],
                    "timestamp_seconds": row.get("timestamp_seconds"),
                    "url": youtube_watch_url(
                        row["youtube_id"], row.get("timestamp_seconds")
                    ),
                }
            anchors_out.append(
                {
                    "anchor_id": row["anchor_id"],
                    "meeting_date": row["meeting_date"],
                    "committee": row["committee"],
                    "headline": row["headline"],
                    "text": row["text"],
                    "chapter_number": row["chapter_number"],
                    "relation": row["relation"],
                    "has_official_vote": row["has_official_vote"],
                    "caveat": row["caveat"],
                    "video": video,
                }
            )
        payload_storylines.append(
            {
                **storyline_summary_dict(storyline),
                "summary": storyline.summary,
                "cast": list(storyline.cast or []),
                "chapters": [
                    {
                        "number": c.number,
                        "title": c.title,
                        "opened_on": c.opened_on.isoformat() if c.opened_on else None,
                        "closed_on": c.closed_on.isoformat() if c.closed_on else None,
                    }
                    for c in storyline.chapters.all()
                ],
                "anchors": anchors_out,
                "markers": markers_by_story.get(storyline.pk, []),
            }
        )

    dates = [
        s.last_anchor_date
        for s in storylines
        if s.last_anchor_date is not None
    ] + [
        s.first_anchor_date
        for s in storylines
        if s.first_anchor_date is not None
    ]
    return {
        "generated_at": timezone.now().isoformat(),
        "date_range": {
            "from": (min(dates).isoformat() if dates else None),
            "to": (max(dates).isoformat() if dates else None),
        },
        "storylines": payload_storylines,
        "links": links,
    }


def pick_recent_open_storyline_for_comic(
    *,
    storyline_id: int | None = None,
    allow_sensitive: bool = False,
) -> Storyline:
    """Resolve the storyline a comic should use (D18/D23)."""
    if storyline_id is not None:
        storyline = Storyline.objects.filter(pk=storyline_id).first()
        if storyline is None:
            raise StorylineError(
                f"No storyline with id {storyline_id}", status=404
            )
    else:
        storyline = None
        for row in Storyline.objects.filter(status=Storyline.Status.OPEN).order_by(
            "-last_anchor_date", "-id"
        ):
            tags = set(row.sensitivity_tags or [])
            if tags & COMIC_SENSITIVITY_SKIP and not allow_sensitive:
                continue
            storyline = row
            break
        if storyline is None:
            raise StorylineError(
                "No eligible open storyline for a comic "
                "(none open, or all carry comic sensitivity tags).",
                status=404,
            )

    tags = set(storyline.sensitivity_tags or [])
    if tags & COMIC_SENSITIVITY_SKIP and not allow_sensitive:
        raise StorylineError(
            "Storyline carries a comic sensitivity tag; "
            "pass allow_sensitive=true to override.",
            status=409,
        )
    return storyline


def storyline_anchor_lines(storyline: Storyline) -> list[str]:
    from api.comics import _anchor_line

    links = (
        StorylineAnchor.objects.filter(storyline=storyline, is_active=True)
        .select_related("anchor", "anchor__transcript", "anchor__transcript__category")
        .order_by("meeting_date", "id")
    )
    lines = [
        f"Storyline question: {storyline.question}",
        f"Storyline summary: {storyline.summary}",
    ]
    for link in links:
        line = _anchor_line(link.anchor)
        if line:
            lines.append(line)
    if len(lines) <= 2:
        raise StorylineError(
            f"Storyline {storyline.pk} has no active anchors to write from.",
            status=400,
        )
    return lines
