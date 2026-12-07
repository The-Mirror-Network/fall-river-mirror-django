"""StorylineDesk orchestrator."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date
from typing import Any, Iterable, Sequence

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from api.meeting_dates import meeting_date_annotation, parse_stored_meeting_date
from api.models import (
    Anchor,
    AnchorStorylineState,
    Storyline,
    StorylineAnchor,
    StorylineDeskRun,
    StorylineEvent,
)
from app.agent_kit.agents.storyline_desk.adjudicator import (
    AdjudicationDecision,
    adjudicate,
)
from app.agent_kit.agents.storyline_desk.candidates import (
    build_candidates_for_anchors,
    find_reextraction_duplicate,
    group_anchors_by_candidates,
)
from app.agent_kit.agents.storyline_desk.lifecycle import (
    attach_anchor,
    create_storyline,
    embed_summary_text,
    field_is_locked,
    log_event,
    set_status,
    sweep_dormant,
)
from app.agent_kit.agents.storyline_desk.links import (
    merge_storylines,
    parent_child_link,
    split_storyline,
)

logger = logging.getLogger(__name__)

# Advisory lock key for desk runs (arbitrary stable int).
DESK_ADVISORY_LOCK_KEY = 874213905


def desk_enabled() -> bool:
    return bool(getattr(settings, "STORYLINE_DESK_ENABLED", False))


def _meeting_date_for(anchor: Anchor) -> date | None:
    if anchor.transcript_id and anchor.transcript:
        return parse_stored_meeting_date(anchor.transcript.meeting_date or "")
    return None


def _acquire_lock() -> bool:
    if connection.vendor != "postgresql":
        return True
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [DESK_ADVISORY_LOCK_KEY])
        row = cursor.fetchone()
        return bool(row and row[0])


def _release_lock() -> None:
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_unlock(%s)", [DESK_ADVISORY_LOCK_KEY])


class StorylineDesk:
    """Orchestrates eligible-anchor processing into storylines."""

    def __init__(self, *, llm=None, dry_run: bool = False):
        self.llm = llm
        self.dry_run = dry_run

    def eligible_anchors(
        self,
        *,
        youtube_ids: Sequence[str] | None = None,
        since: date | None = None,
        limit: int | None = None,
        backfill: bool = False,
    ) -> list[Anchor]:
        day_field = meeting_date_annotation("transcript__meeting_date")
        qs = (
            Anchor.objects.filter(doc_type="factual_anchor")
            .exclude(embedding=None)
            .select_related("transcript", "transcript__category")
            .annotate(_meeting_day=day_field)
        )
        if youtube_ids:
            cleaned = [y for y in youtube_ids if y]
            if cleaned:
                qs = qs.filter(transcript_id__in=cleaned)

        # Eligible = missing AnchorStorylineState OR state=pending.
        state_by_anchor = {
            row.anchor_id: row.state
            for row in AnchorStorylineState.objects.all().only("anchor_id", "state")
        }
        rows = list(qs.order_by("_meeting_day", "id"))
        eligible: list[Anchor] = []
        for row in rows:
            state = state_by_anchor.get(row.pk)
            if state is None or state == AnchorStorylineState.State.PENDING:
                eligible.append(row)
        if since is not None:
            eligible = [
                a
                for a in eligible
                if (_meeting_date_for(a) or date.min) >= since
            ]
        if limit is not None and limit > 0:
            eligible = eligible[:limit]
        return eligible

    def run(
        self,
        *,
        youtube_ids: Sequence[str] | None = None,
        since: date | None = None,
        limit: int | None = None,
        backfill: bool = False,
        trigger: str = StorylineDeskRun.Trigger.COMMAND,
    ) -> StorylineDeskRun:
        got_lock = _acquire_lock()
        if not got_lock:
            run = StorylineDeskRun.objects.create(
                trigger=trigger,
                youtube_ids=list(youtube_ids or []),
                status=StorylineDeskRun.Status.FAILED,
                error="Could not acquire desk advisory lock",
                finished_at=timezone.now(),
            )
            return run

        run = StorylineDeskRun.objects.create(
            trigger=trigger,
            youtube_ids=list(youtube_ids or []),
            status=(
                StorylineDeskRun.Status.DRY_RUN
                if self.dry_run
                else StorylineDeskRun.Status.RUNNING
            ),
        )
        report: dict[str, Any] = {
            "storylines_created": [],
            "reopened": [],
            "resolved": [],
            "woken": [],
            "candidates": 0,
            "parked": 0,
            "duplicates": 0,
            "assigned": 0,
            "dormant": [],
            "errors": [],
        }
        try:
            anchors = self.eligible_anchors(
                youtube_ids=youtube_ids,
                since=since,
                limit=limit,
                backfill=backfill,
            )
            run.anchors_considered = len(anchors)
            run.save(update_fields=["anchors_considered"])

            # Group by meeting date for chronological replay.
            by_meeting: dict[date | None, list[Anchor]] = defaultdict(list)
            for anchor in anchors:
                by_meeting[_meeting_date_for(anchor)].append(anchor)
            meeting_keys = sorted(by_meeting.keys(), key=lambda d: d or date.min)

            for meeting in meeting_keys:
                batch = by_meeting[meeting]
                self._process_meeting(batch, run=run, report=report)

            dormant_ids = sweep_dormant(desk_run=run, dry_run=self.dry_run)
            report["dormant"] = dormant_ids

            run.report = report
            if run.status != StorylineDeskRun.Status.DRY_RUN:
                run.status = StorylineDeskRun.Status.DONE
            run.finished_at = timezone.now()
            run.save()
            return run
        except Exception as exc:  # noqa: BLE001
            logger.exception("storyline desk run failed")
            run.status = StorylineDeskRun.Status.FAILED
            run.error = str(exc)
            run.report = report
            run.finished_at = timezone.now()
            run.save()
            return run
        finally:
            _release_lock()

    def _process_meeting(
        self,
        anchors: list[Anchor],
        *,
        run: StorylineDeskRun,
        report: dict[str, Any],
    ) -> None:
        if not anchors:
            return

        # Duplicate guard first (vector only).
        remaining: list[Anchor] = []
        same_by_transcript: dict[str, list[Anchor]] = defaultdict(list)
        for a in anchors:
            if a.transcript_id:
                same_by_transcript[a.transcript_id].append(a)
        # Also load other runs' anchors for these transcripts.
        transcript_ids = [a.transcript_id for a in anchors if a.transcript_id]
        existing_same = list(
            Anchor.objects.filter(
                transcript_id__in=transcript_ids,
                doc_type="factual_anchor",
            ).exclude(pk__in=[a.pk for a in anchors])
        )
        for a in existing_same:
            same_by_transcript[a.transcript_id].append(a)

        for anchor in anchors:
            dup = find_reextraction_duplicate(
                anchor,
                same_transcript_anchors=same_by_transcript.get(
                    anchor.transcript_id or "", []
                ),
            )
            if dup is None:
                remaining.append(anchor)
                continue
            self._handle_duplicate(anchor, dup, run=run, report=report)

        if not remaining:
            return

        # Candidate search includes earlier-in-batch anchors as pool after
        # they would become candidates; we pass remaining as extra pool too
        # so same-meeting pairs can create (D17).
        candidate_map = build_candidates_for_anchors(
            remaining, extra_pool=remaining
        )
        groups = group_anchors_by_candidates(candidate_map)

        for group_ids in groups:
            group_map = {aid: candidate_map[aid] for aid in group_ids}
            decisions, usage = adjudicate(group_map, llm=self.llm)
            run.llm_calls += int(usage.get("llm_calls") or 0)
            run.input_tokens += int(usage.get("input_tokens") or 0)
            run.output_tokens += int(usage.get("output_tokens") or 0)
            run.thinking_tokens += int(usage.get("thinking_tokens") or 0)
            run.save(
                update_fields=[
                    "llm_calls",
                    "input_tokens",
                    "output_tokens",
                    "thinking_tokens",
                ]
            )

            # Invalid LLM → leave pending (do not mark processed).
            pending_errors = [
                d
                for d in decisions
                if d.error in {"llm error; left pending", "invalid llm json; left pending"}
            ]
            if pending_errors and len(pending_errors) == len(decisions):
                report["errors"].append(
                    {
                        "meeting": str(_meeting_date_for(remaining[0])),
                        "error": pending_errors[0].error,
                        "anchor_ids": [d.anchor_id for d in pending_errors],
                    }
                )
                continue

            if self.dry_run:
                self._record_dry_run(decisions, report=report, candidate_map=group_map)
                run.anchors_processed += len(decisions)
                continue

            with transaction.atomic():
                self._apply_decisions(
                    decisions,
                    candidate_map=group_map,
                    run=run,
                    report=report,
                )

        run.anchors_processed = (run.anchors_processed or 0) + len(anchors)
        run.save(update_fields=["anchors_processed"])

    def _handle_duplicate(
        self,
        anchor: Anchor,
        original: Anchor,
        *,
        run: StorylineDeskRun,
        report: dict[str, Any],
    ) -> None:
        report["duplicates"] += 1
        if self.dry_run:
            return
        links = list(
            StorylineAnchor.objects.filter(anchor=original, is_active=True)
        )
        if links:
            for link in links:
                attach_anchor(
                    link.storyline,
                    anchor,
                    relation=link.relation,
                    chapter_number=link.chapter_number,
                    meeting_date=_meeting_date_for(anchor) or link.meeting_date,
                    duplicate_of=original,
                    desk_run=run,
                    note=f"Re-extraction duplicate of anchor {original.pk}",
                    event_kind=StorylineEvent.Kind.DUPLICATE_ATTACHED,
                )
            self._mark_state(
                anchor,
                AnchorStorylineState.State.DUPLICATE,
                run=run,
                note=f"duplicate of {original.pk}",
            )
            return
        # Original in candidate pool (or nowhere): park as duplicate candidate.
        self._mark_state(
            anchor,
            AnchorStorylineState.State.DUPLICATE,
            run=run,
            note=f"duplicate of {original.pk} (pool)",
        )

    def _mark_state(
        self,
        anchor: Anchor,
        state: str,
        *,
        run: StorylineDeskRun,
        note: str = "",
        best_similarity: float | None = None,
    ) -> None:
        if self.dry_run and state != AnchorStorylineState.State.DUPLICATE:
            # Dry-run still records nothing durable except the DeskRun report.
            return
        row, _ = AnchorStorylineState.objects.update_or_create(
            anchor=anchor,
            defaults={
                "state": state,
                "processed_at": timezone.now(),
                "desk_run": run,
                "note": note,
                "best_similarity": best_similarity,
            },
        )
        return row

    def _record_dry_run(
        self,
        decisions: list[AdjudicationDecision],
        *,
        report: dict[str, Any],
        candidate_map: dict,
    ) -> None:
        for d in decisions:
            if d.parked:
                report["parked"] += 1
                continue
            if d.action == "candidate":
                report["candidates"] += 1
            elif d.action == "create":
                report["storylines_created"].append(
                    {
                        "anchor_id": d.anchor_id,
                        "title": (d.new_storyline or {}).get("title"),
                        "question": (d.new_storyline or {}).get("question"),
                        "pool_anchor_ids": d.pool_anchor_ids,
                        "reason": d.reason,
                    }
                )
            elif d.action == "assign":
                report["assigned"] += 1
                if d.structural == "reopen":
                    report["reopened"].append(
                        {"anchor_id": d.anchor_id, "storyline_id": d.storyline_id}
                    )
                if d.structural == "resolve":
                    report["resolved"].append(
                        {"anchor_id": d.anchor_id, "storyline_id": d.storyline_id}
                    )
                if d.structural == "none":
                    # wake check happens in apply; approximate here
                    pass

    def _apply_decisions(
        self,
        decisions: list[AdjudicationDecision],
        *,
        candidate_map: dict,
        run: StorylineDeskRun,
        report: dict[str, Any],
    ) -> None:
        anchors_by_id = {
            aid: cands.anchor for aid, cands in candidate_map.items()
        }
        # Track same-batch creates so two create decisions sharing pool partners
        # collapse into one storyline.
        created_for_anchor: dict[int, Storyline] = {}

        for decision in decisions:
            anchor = anchors_by_id.get(decision.anchor_id)
            if anchor is None:
                continue
            best = None
            cands = candidate_map.get(decision.anchor_id)
            if cands is not None:
                best = cands.best_similarity

            if decision.error in {
                "llm error; left pending",
                "invalid llm json; left pending",
            }:
                continue

            if decision.parked:
                self._mark_state(
                    anchor,
                    AnchorStorylineState.State.PARKED,
                    run=run,
                    note=decision.error or decision.reason or "parked",
                    best_similarity=best,
                )
                report["parked"] += 1
                continue

            if decision.action == "candidate":
                self._mark_state(
                    anchor,
                    AnchorStorylineState.State.CANDIDATE,
                    run=run,
                    note=decision.reason or "candidate",
                    best_similarity=best,
                )
                report["candidates"] += 1
                continue

            if decision.action == "create":
                # Reuse storyline if a pool partner already created one this batch.
                existing = None
                for pid in decision.pool_anchor_ids:
                    if pid in created_for_anchor:
                        existing = created_for_anchor[pid]
                        break
                if existing is not None:
                    attach_anchor(
                        existing,
                        anchor,
                        relation=decision.relation or StorylineAnchor.Relation.CONTINUES,
                        meeting_date=_meeting_date_for(anchor),
                        confidence=decision.confidence,
                        note=decision.reason,
                        desk_run=run,
                    )
                    created_for_anchor[anchor.pk] = existing
                    self._mark_state(
                        anchor,
                        AnchorStorylineState.State.ASSIGNED,
                        run=run,
                        best_similarity=best,
                    )
                    self._maybe_add_tags(existing, decision, run=run)
                    report["assigned"] += 1
                    continue

                partners: list[Anchor] = []
                for pid in decision.pool_anchor_ids:
                    partner = Anchor.objects.filter(pk=pid).first()
                    if partner is not None:
                        partners.append(partner)
                founding = [
                    (
                        anchor,
                        _meeting_date_for(anchor),
                        decision.relation or StorylineAnchor.Relation.OPENS,
                    )
                ]
                for partner in partners:
                    founding.append(
                        (
                            partner,
                            _meeting_date_for(partner),
                            StorylineAnchor.Relation.CONTINUES,
                        )
                    )
                ns = decision.new_storyline or {}
                storyline = create_storyline(
                    title=ns.get("title") or "Untitled storyline",
                    question=ns.get("question") or "Open question?",
                    summary=ns.get("summary") or "",
                    cast=ns.get("cast") or [],
                    sensitivity_tags=ns.get("sensitivity_tags") or [],
                    anchors=founding,
                    desk_run=run,
                    confidence=decision.confidence,
                )
                created_for_anchor[anchor.pk] = storyline
                for partner in partners:
                    created_for_anchor[partner.pk] = storyline
                    self._mark_state(
                        partner,
                        AnchorStorylineState.State.ASSIGNED,
                        run=run,
                    )
                self._mark_state(
                    anchor,
                    AnchorStorylineState.State.ASSIGNED,
                    run=run,
                    best_similarity=best,
                )
                report["storylines_created"].append(
                    {"id": storyline.pk, "title": storyline.title}
                )

                if decision.structural == "parent_child" and decision.related_storyline_ids:
                    parent = Storyline.objects.filter(
                        pk=decision.related_storyline_ids[0]
                    ).first()
                    if parent:
                        parent_child_link(
                            parent,
                            storyline,
                            reason=decision.reason or "Question changed",
                            desk_run=run,
                        )
                continue

            if decision.action == "assign" and decision.storyline_id:
                storyline = Storyline.objects.filter(pk=decision.storyline_id).first()
                if storyline is None:
                    self._mark_state(
                        anchor,
                        AnchorStorylineState.State.PARKED,
                        run=run,
                        note="assign target missing",
                        best_similarity=best,
                    )
                    report["parked"] += 1
                    continue

                # Manual status lock: desk logs proposal instead of overriding.
                if (
                    decision.structural in {"reopen", "resolve"}
                    and field_is_locked(storyline, "status")
                ):
                    log_event(
                        storyline,
                        StorylineEvent.Kind.PROPOSAL,
                        reason=decision.reason or "desk proposed status change",
                        desk_run=run,
                        anchor=anchor,
                        payload={
                            "structural": decision.structural,
                            "locked_fields": storyline.locked_fields,
                        },
                    )
                elif decision.structural == "reopen":
                    set_status(
                        storyline,
                        Storyline.Status.OPEN,
                        reason=decision.reason or "Reopened",
                        desk_run=run,
                        anchor=anchor,
                        new_chapter=True,
                        chapter_opened_on=_meeting_date_for(anchor),
                    )
                    report["reopened"].append(storyline.pk)
                elif (
                    decision.structural != "reopen"
                    and storyline.status == Storyline.Status.DORMANT
                ):
                    set_status(
                        storyline,
                        Storyline.Status.OPEN,
                        reason=decision.reason or "Woken by new anchor",
                        desk_run=run,
                        anchor=anchor,
                        chapter_opened_on=_meeting_date_for(anchor),
                    )
                    report["woken"].append(storyline.pk)
                elif decision.structural == "resolve":
                    if field_is_locked(storyline, "status"):
                        log_event(
                            storyline,
                            StorylineEvent.Kind.PROPOSAL,
                            reason=decision.reason or "desk proposed resolve",
                            desk_run=run,
                            anchor=anchor,
                        )
                    else:
                        set_status(
                            storyline,
                            Storyline.Status.RESOLVED,
                            reason=decision.reason or "Resolved",
                            desk_run=run,
                            anchor=anchor,
                            chapter_opened_on=_meeting_date_for(anchor),
                        )
                        report["resolved"].append(storyline.pk)

                attach_anchor(
                    storyline,
                    anchor,
                    relation=decision.relation or StorylineAnchor.Relation.CONTINUES,
                    meeting_date=_meeting_date_for(anchor),
                    confidence=decision.confidence,
                    note=decision.reason,
                    desk_run=run,
                )
                if decision.updated_summary and not field_is_locked(
                    storyline, "summary"
                ):
                    storyline.summary = decision.updated_summary
                    storyline.save(update_fields=["summary", "updated_at"])
                    if embed_summary_text(storyline):
                        run.embedding_calls = (run.embedding_calls or 0) + 1
                        run.save(update_fields=["embedding_calls"])
                elif decision.updated_summary and field_is_locked(storyline, "summary"):
                    log_event(
                        storyline,
                        StorylineEvent.Kind.PROPOSAL,
                        reason="desk proposed summary update",
                        desk_run=run,
                        anchor=anchor,
                        payload={"updated_summary": decision.updated_summary},
                    )

                self._maybe_add_tags(storyline, decision, run=run)

                if decision.structural == "merge" and decision.related_storyline_ids:
                    others = list(
                        Storyline.objects.filter(pk__in=decision.related_storyline_ids)
                    )
                    if others:
                        merge_storylines(
                            storyline,
                            others,
                            reason=decision.reason or "Merged",
                            desk_run=run,
                        )
                if decision.structural == "split" and decision.new_storyline:
                    ns = decision.new_storyline
                    try:
                        split_storyline(
                            storyline,
                            anchor_ids=[anchor.pk],
                            title=ns.get("title") or "Split storyline",
                            question=ns.get("question") or storyline.question,
                            reason=decision.reason or "Split",
                            summary=ns.get("summary") or "",
                            created_by=Storyline.CreatedBy.DESK,
                            desk_run=run,
                        )
                    except ValueError:
                        pass

                self._mark_state(
                    anchor,
                    AnchorStorylineState.State.ASSIGNED,
                    run=run,
                    best_similarity=best,
                )
                report["assigned"] += 1
                continue

            # Fallback
            self._mark_state(
                anchor,
                AnchorStorylineState.State.CANDIDATE,
                run=run,
                note="fallback candidate",
                best_similarity=best,
            )
            report["candidates"] += 1

    def _maybe_add_tags(
        self,
        storyline: Storyline,
        decision: AdjudicationDecision,
        *,
        run: StorylineDeskRun,
    ) -> None:
        added = list(decision.added_sensitivity_tags or [])
        if not added:
            return
        if field_is_locked(storyline, "sensitivity_tags"):
            log_event(
                storyline,
                StorylineEvent.Kind.PROPOSAL,
                reason="desk proposed sensitivity tags",
                desk_run=run,
                payload={"added_sensitivity_tags": added},
            )
            return
        current = list(storyline.sensitivity_tags or [])
        changed = False
        for tag in added:
            if tag not in current:
                current.append(tag)
                changed = True
                log_event(
                    storyline,
                    StorylineEvent.Kind.TAG_ADDED,
                    reason=decision.reason
                    or f"Automatic sensitivity tag '{tag}' from anchor {decision.anchor_id}",
                    desk_run=run,
                    payload={"tag": tag, "anchor_id": decision.anchor_id},
                )
        if changed:
            storyline.sensitivity_tags = current
            storyline.save(update_fields=["sensitivity_tags", "updated_at"])
