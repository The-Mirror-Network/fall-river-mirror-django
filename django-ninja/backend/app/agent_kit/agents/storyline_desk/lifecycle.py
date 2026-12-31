"""Status transitions, chapters, dormancy, and embedding recompute."""

from __future__ import annotations

import logging
import math
from datetime import date, timedelta
from typing import Iterable, Sequence

from django.conf import settings
from django.db.models import Min, Max
from django.utils import timezone
from django.utils.text import slugify

from api.models import (
    Anchor,
    Storyline,
    StorylineAnchor,
    StorylineChapter,
    StorylineDeskRun,
    StorylineEvent,
)
from api.rag_constants import DEFAULT_EMBEDDING_MODEL
from app.agent_kit.agents.storyline_desk.candidates import _as_vector, cosine_similarity

logger = logging.getLogger(__name__)


def dormant_days() -> int:
    return int(getattr(settings, "STORYLINE_DORMANT_DAYS", 30))


def unique_storyline_slug(title: str) -> str:
    base = slugify(title or "")[:100] or "storyline"
    slug = base
    n = 2
    while Storyline.objects.filter(slug=slug).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug


def log_event(
    storyline: Storyline,
    kind: str,
    *,
    reason: str = "",
    actor: str = "desk",
    chapter_number: int | None = None,
    anchor: Anchor | None = None,
    related_storyline: Storyline | None = None,
    desk_run: StorylineDeskRun | None = None,
    payload: dict | None = None,
) -> StorylineEvent:
    return StorylineEvent.objects.create(
        storyline=storyline,
        kind=kind,
        reason=reason or "",
        actor=actor,
        chapter_number=chapter_number,
        anchor=anchor,
        related_storyline=related_storyline,
        desk_run=desk_run,
        payload=payload or {},
    )


def ensure_chapter(
    storyline: Storyline,
    number: int,
    *,
    opened_on: date | None = None,
    opening_reason: str = "",
) -> StorylineChapter:
    chapter, created = StorylineChapter.objects.get_or_create(
        storyline=storyline,
        number=number,
        defaults={
            "opened_on": opened_on,
            "opening_reason": opening_reason,
        },
    )
    if not created and opened_on and chapter.opened_on is None:
        chapter.opened_on = opened_on
        chapter.opening_reason = opening_reason or chapter.opening_reason
        chapter.save(update_fields=["opened_on", "opening_reason"])
    return chapter


def refresh_anchor_dates(storyline: Storyline) -> None:
    stats = StorylineAnchor.objects.filter(
        storyline=storyline, is_active=True
    ).aggregate(first=Min("meeting_date"), last=Max("meeting_date"))
    storyline.first_anchor_date = stats["first"]
    storyline.last_anchor_date = stats["last"]
    storyline.save(update_fields=["first_anchor_date", "last_anchor_date", "updated_at"])


def mean_unit_vector(vectors: Sequence[Sequence[float]]) -> list[float] | None:
    if not vectors:
        return None
    dim = len(vectors[0])
    if dim == 0:
        return None
    acc = [0.0] * dim
    count = 0
    for vec in vectors:
        if len(vec) != dim:
            continue
        for i, value in enumerate(vec):
            acc[i] += float(value)
        count += 1
    if count == 0:
        return None
    acc = [x / count for x in acc]
    norm = math.sqrt(sum(x * x for x in acc))
    if norm <= 0:
        return None
    return [x / norm for x in acc]


def recompute_centroid(storyline: Storyline) -> bool:
    """Recompute centroid from active linked anchors. Returns True if updated."""
    vectors: list[list[float]] = []
    links = StorylineAnchor.objects.filter(
        storyline=storyline, is_active=True
    ).select_related("anchor")
    for link in links:
        vec = _as_vector(getattr(link.anchor, "embedding", None))
        if vec is not None:
            vectors.append(vec)
    centroid = mean_unit_vector(vectors)
    storyline.centroid_embedding = centroid
    storyline.embedding_model = (
        storyline.embedding_model or DEFAULT_EMBEDDING_MODEL
    )
    storyline.save(
        update_fields=["centroid_embedding", "embedding_model", "updated_at"]
    )
    return centroid is not None


def embed_summary_text(storyline: Storyline) -> bool:
    """Embed question+summary. Returns True if an embedding call was made."""
    text = f"{storyline.question}\n{storyline.summary}".strip()
    if not text:
        return False
    try:
        from api.embeddings import embed_texts

        vectors = embed_texts([text])
    except Exception:  # noqa: BLE001
        logger.exception("storyline summary embed failed for %s", storyline.pk)
        return False
    if not vectors:
        return False
    storyline.summary_embedding = vectors[0]
    storyline.save(update_fields=["summary_embedding", "updated_at"])
    return True


def set_status(
    storyline: Storyline,
    status: str,
    *,
    reason: str,
    actor: str = "desk",
    desk_run: StorylineDeskRun | None = None,
    anchor: Anchor | None = None,
    new_chapter: bool = False,
    chapter_opened_on: date | None = None,
) -> Storyline:
    now = timezone.now()
    old = storyline.status
    if status == Storyline.Status.OPEN and old == Storyline.Status.RESOLVED and new_chapter:
        # Close previous chapter if open.
        prev = StorylineChapter.objects.filter(
            storyline=storyline, number=storyline.current_chapter
        ).first()
        if prev and prev.closed_on is None:
            prev.closed_on = chapter_opened_on or timezone.localdate()
            prev.closing_reason = reason
            prev.save(update_fields=["closed_on", "closing_reason"])
        storyline.current_chapter = int(storyline.current_chapter or 1) + 1
        ensure_chapter(
            storyline,
            storyline.current_chapter,
            opened_on=chapter_opened_on or timezone.localdate(),
            opening_reason=reason,
        )
        kind = StorylineEvent.Kind.REOPENED
    elif status == Storyline.Status.OPEN and old == Storyline.Status.DORMANT:
        kind = StorylineEvent.Kind.WOKEN
        storyline.dormant_at = None
    elif status == Storyline.Status.RESOLVED:
        kind = StorylineEvent.Kind.RESOLVED
        storyline.resolved_at = now
        chapter = StorylineChapter.objects.filter(
            storyline=storyline, number=storyline.current_chapter
        ).first()
        if chapter and chapter.closed_on is None:
            chapter.closed_on = chapter_opened_on or timezone.localdate()
            chapter.closing_reason = reason
            chapter.save(update_fields=["closed_on", "closing_reason"])
    elif status == Storyline.Status.DORMANT:
        kind = StorylineEvent.Kind.DORMANT
        storyline.dormant_at = now
    else:
        kind = StorylineEvent.Kind.EDITED

    storyline.status = status
    storyline.status_reason = reason
    storyline.status_changed_at = now
    storyline.save()
    log_event(
        storyline,
        kind,
        reason=reason,
        actor=actor,
        chapter_number=storyline.current_chapter,
        anchor=anchor,
        desk_run=desk_run,
        payload={"from": old, "to": status},
    )
    return storyline


def attach_anchor(
    storyline: Storyline,
    anchor: Anchor,
    *,
    relation: str = StorylineAnchor.Relation.CONTINUES,
    chapter_number: int | None = None,
    meeting_date: date | None = None,
    attached_by: str = StorylineAnchor.AttachedBy.DESK,
    confidence: float | None = None,
    note: str = "",
    duplicate_of: Anchor | None = None,
    desk_run: StorylineDeskRun | None = None,
    actor: str = "desk",
    event_kind: str | None = None,
) -> StorylineAnchor:
    chapter = chapter_number or storyline.current_chapter or 1
    ensure_chapter(storyline, chapter, opened_on=meeting_date)
    link, created = StorylineAnchor.objects.get_or_create(
        storyline=storyline,
        anchor=anchor,
        defaults={
            "chapter_number": chapter,
            "meeting_date": meeting_date,
            "relation": relation,
            "attached_by": attached_by,
            "confidence": confidence,
            "note": note,
            "duplicate_of": duplicate_of,
            "is_active": True,
        },
    )
    if not created:
        # Already linked; keep existing unless reactivating.
        if not link.is_active:
            link.is_active = True
            link.note = note or link.note
            link.save(update_fields=["is_active", "note"])
        refresh_anchor_dates(storyline)
        recompute_centroid(storyline)
        return link

    kind = event_kind or (
        StorylineEvent.Kind.DUPLICATE_ATTACHED
        if duplicate_of is not None
        else StorylineEvent.Kind.ANCHOR_ATTACHED
    )
    log_event(
        storyline,
        kind,
        reason=note or relation,
        actor=actor,
        chapter_number=chapter,
        anchor=anchor,
        desk_run=desk_run,
        payload={
            "relation": relation,
            "duplicate_of": duplicate_of.pk if duplicate_of else None,
        },
    )
    refresh_anchor_dates(storyline)
    recompute_centroid(storyline)
    return link


def detach_anchor(
    storyline: Storyline,
    anchor: Anchor,
    *,
    reason: str,
    actor: str,
    desk_run: StorylineDeskRun | None = None,
) -> bool:
    link = StorylineAnchor.objects.filter(
        storyline=storyline, anchor=anchor, is_active=True
    ).first()
    if link is None:
        return False
    link.is_active = False
    link.save(update_fields=["is_active"])
    log_event(
        storyline,
        StorylineEvent.Kind.ANCHOR_DETACHED,
        reason=reason,
        actor=actor,
        chapter_number=link.chapter_number,
        anchor=anchor,
        desk_run=desk_run,
    )
    refresh_anchor_dates(storyline)
    recompute_centroid(storyline)
    return True


def create_storyline(
    *,
    title: str,
    question: str,
    summary: str = "",
    cast: list | None = None,
    sensitivity_tags: list | None = None,
    anchors: Sequence[tuple[Anchor, date | None, str]] = (),
    created_by: str = Storyline.CreatedBy.DESK,
    actor: str = "desk",
    desk_run: StorylineDeskRun | None = None,
    confidence: float | None = None,
) -> Storyline:
    storyline = Storyline.objects.create(
        slug=unique_storyline_slug(title),
        title=title,
        question=question,
        summary=summary or "",
        cast=list(cast or []),
        sensitivity_tags=[
            t for t in (sensitivity_tags or []) if t and t != "none"
        ],
        status=Storyline.Status.OPEN,
        status_reason="Created",
        status_changed_at=timezone.now(),
        current_chapter=1,
        created_by=created_by,
    )
    ensure_chapter(
        storyline,
        1,
        opened_on=anchors[0][1] if anchors else timezone.localdate(),
        opening_reason="Created",
    )
    log_event(
        storyline,
        StorylineEvent.Kind.CREATED,
        reason=f"Created: {question}",
        actor=actor,
        chapter_number=1,
        desk_run=desk_run,
        payload={"title": title, "question": question},
    )
    for index, (anchor, meeting_date, relation) in enumerate(anchors):
        attach_anchor(
            storyline,
            anchor,
            relation=relation
            or (
                StorylineAnchor.Relation.OPENS
                if index == 0
                else StorylineAnchor.Relation.CONTINUES
            ),
            meeting_date=meeting_date,
            attached_by=(
                StorylineAnchor.AttachedBy.MANUAL
                if created_by == Storyline.CreatedBy.MANUAL
                else StorylineAnchor.AttachedBy.DESK
            ),
            confidence=confidence,
            note="Founding anchor" if index == 0 else "",
            desk_run=desk_run,
            actor=actor,
        )
    embed_summary_text(storyline)
    return storyline


def sweep_dormant(
    *,
    today: date | None = None,
    desk_run: StorylineDeskRun | None = None,
    dry_run: bool = False,
) -> list[int]:
    """Mark open storylines dormant after STORYLINE_DORMANT_DAYS of silence."""
    today = today or timezone.localdate()
    cutoff = today - timedelta(days=dormant_days())
    qs = Storyline.objects.filter(
        status=Storyline.Status.OPEN,
        last_anchor_date__lt=cutoff,
    )
    changed: list[int] = []
    for storyline in qs:
        reason = (
            f"Dormant: no new anchors since {storyline.last_anchor_date} "
            f"({dormant_days()} days); still open, only quiet"
        )
        if dry_run:
            changed.append(storyline.pk)
            continue
        set_status(
            storyline,
            Storyline.Status.DORMANT,
            reason=reason,
            actor="desk",
            desk_run=desk_run,
        )
        changed.append(storyline.pk)
    return changed


def field_is_locked(storyline: Storyline, field: str) -> bool:
    locked = storyline.locked_fields or []
    return field in locked
