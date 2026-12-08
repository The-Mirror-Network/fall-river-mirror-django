"""Parent/child, split, and merge operations for storylines."""

from __future__ import annotations

from datetime import date
from typing import Sequence

from django.utils import timezone

from api.models import (
    Anchor,
    Storyline,
    StorylineAnchor,
    StorylineDeskRun,
    StorylineEvent,
    StorylineLink,
)
from app.agent_kit.agents.storyline_desk.lifecycle import (
    attach_anchor,
    create_storyline,
    ensure_chapter,
    log_event,
    recompute_centroid,
    refresh_anchor_dates,
)


def link_storylines(
    from_storyline: Storyline,
    to_storyline: Storyline,
    *,
    kind: str,
    reason: str,
    created_by: str = StorylineLink.CreatedBy.DESK,
    actor: str = "desk",
    desk_run: StorylineDeskRun | None = None,
) -> StorylineLink:
    link, _created = StorylineLink.objects.get_or_create(
        from_storyline=from_storyline,
        to_storyline=to_storyline,
        kind=kind,
        defaults={"reason": reason, "created_by": created_by},
    )
    if not _created and reason and link.reason != reason:
        link.reason = reason
        link.save(update_fields=["reason"])
    log_event(
        from_storyline,
        StorylineEvent.Kind.LINKED,
        reason=reason,
        actor=actor,
        related_storyline=to_storyline,
        desk_run=desk_run,
        payload={"kind": kind, "direction": "from"},
    )
    log_event(
        to_storyline,
        StorylineEvent.Kind.LINKED,
        reason=reason,
        actor=actor,
        related_storyline=from_storyline,
        desk_run=desk_run,
        payload={"kind": kind, "direction": "to"},
    )
    return link


def merge_storylines(
    survivor: Storyline,
    merged: Sequence[Storyline],
    *,
    reason: str,
    actor: str = "desk",
    created_by: str = StorylineLink.CreatedBy.DESK,
    desk_run: StorylineDeskRun | None = None,
) -> Storyline:
    now = timezone.now()
    for other in merged:
        if other.pk == survivor.pk:
            continue
        # Move active anchors onto survivor (keep originals readable via link).
        for sa in StorylineAnchor.objects.filter(storyline=other, is_active=True):
            attach_anchor(
                survivor,
                sa.anchor,
                relation=sa.relation,
                chapter_number=survivor.current_chapter,
                meeting_date=sa.meeting_date,
                attached_by=sa.attached_by,
                confidence=sa.confidence,
                note=f"Merged from storyline {other.pk}: {sa.note}".strip(),
                desk_run=desk_run,
                actor=actor,
            )
        other.status = Storyline.Status.MERGED
        other.merged_into = survivor
        other.status_reason = reason
        other.status_changed_at = now
        other.save(
            update_fields=[
                "status",
                "merged_into",
                "status_reason",
                "status_changed_at",
                "updated_at",
            ]
        )
        link_storylines(
            other,
            survivor,
            kind=StorylineLink.Kind.MERGE,
            reason=reason,
            created_by=created_by,
            actor=actor,
            desk_run=desk_run,
        )
        log_event(
            other,
            StorylineEvent.Kind.MERGED_AWAY,
            reason=reason,
            actor=actor,
            related_storyline=survivor,
            desk_run=desk_run,
        )
        log_event(
            survivor,
            StorylineEvent.Kind.MERGED_IN,
            reason=reason,
            actor=actor,
            related_storyline=other,
            desk_run=desk_run,
        )
    refresh_anchor_dates(survivor)
    recompute_centroid(survivor)
    return survivor


def split_storyline(
    source: Storyline,
    *,
    anchor_ids: Sequence[int],
    title: str,
    question: str,
    reason: str,
    summary: str = "",
    actor: str = "desk",
    created_by: str = Storyline.CreatedBy.MANUAL,
    desk_run: StorylineDeskRun | None = None,
) -> Storyline:
    links = list(
        StorylineAnchor.objects.filter(
            storyline=source,
            anchor_id__in=list(anchor_ids),
            is_active=True,
        ).select_related("anchor")
    )
    if not links:
        raise ValueError("No active anchors to split off")
    founding: list[tuple[Anchor, date | None, str]] = [
        (link.anchor, link.meeting_date, link.relation) for link in links
    ]
    child = create_storyline(
        title=title,
        question=question,
        summary=summary or source.summary,
        cast=list(source.cast or []),
        sensitivity_tags=list(source.sensitivity_tags or []),
        anchors=founding,
        created_by=created_by,
        actor=actor,
        desk_run=desk_run,
    )
    # Deactivate on source.
    for link in links:
        link.is_active = False
        link.save(update_fields=["is_active"])
        log_event(
            source,
            StorylineEvent.Kind.ANCHOR_DETACHED,
            reason=f"Split off to storyline {child.pk}: {reason}",
            actor=actor,
            chapter_number=link.chapter_number,
            anchor=link.anchor,
            desk_run=desk_run,
            related_storyline=child,
        )
    link_storylines(
        source,
        child,
        kind=StorylineLink.Kind.SPLIT,
        reason=reason,
        created_by=(
            StorylineLink.CreatedBy.MANUAL
            if created_by == Storyline.CreatedBy.MANUAL
            else StorylineLink.CreatedBy.DESK
        ),
        actor=actor,
        desk_run=desk_run,
    )
    log_event(
        source,
        StorylineEvent.Kind.SPLIT,
        reason=reason,
        actor=actor,
        related_storyline=child,
        desk_run=desk_run,
    )
    refresh_anchor_dates(source)
    recompute_centroid(source)
    return child


def parent_child_link(
    parent: Storyline,
    child: Storyline,
    *,
    reason: str,
    actor: str = "desk",
    desk_run: StorylineDeskRun | None = None,
) -> StorylineLink:
    return link_storylines(
        parent,
        child,
        kind=StorylineLink.Kind.PARENT_CHILD,
        reason=reason,
        actor=actor,
        desk_run=desk_run,
    )
