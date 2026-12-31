"""Vector candidate search for the storyline desk (no LLM)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from django.conf import settings
from django.db.models import Max

from api.models import Anchor, AnchorStorylineState, Storyline, StorylineAnchor

logger = logging.getLogger(__name__)


def _t_floor() -> float:
    return float(getattr(settings, "STORYLINE_T_FLOOR", 0.45))


def _t_dup() -> float:
    return float(getattr(settings, "STORYLINE_T_DUP", 0.95))


def _k_storylines() -> int:
    return int(getattr(settings, "STORYLINE_K_STORYLINES", 5))


def _k_pool() -> int:
    return int(getattr(settings, "STORYLINE_K_POOL", 5))


def cosine_similarity(a: Sequence[float] | None, b: Sequence[float] | None) -> float | None:
    if a is None or b is None:
        return None
    if len(a) != len(b) or not a:
        return None
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        fx = float(x)
        fy = float(y)
        dot += fx * fy
        na += fx * fx
        nb += fy * fy
    if na <= 0.0 or nb <= 0.0:
        return None
    return dot / ((na ** 0.5) * (nb ** 0.5))


def _as_vector(value: Any) -> list[float] | None:
    if value is None:
        return None
    if isinstance(value, str):
        # SQLite test path stores vectors as text; skip ranking.
        return None
    try:
        return [float(x) for x in value]
    except (TypeError, ValueError):
        return None


@dataclass
class StorylineCandidate:
    storyline_id: int
    score: float
    status: str
    question: str
    summary: str
    current_chapter: int
    sensitivity_tags: list[str]
    recent_anchors: list[dict] = field(default_factory=list)


@dataclass
class PoolCandidate:
    anchor_id: int
    score: float
    headline: str
    text: str
    meeting_date: str
    committee: str


@dataclass
class AnchorCandidates:
    anchor: Anchor
    storylines: list[StorylineCandidate] = field(default_factory=list)
    pool: list[PoolCandidate] = field(default_factory=list)
    best_similarity: float | None = None


def find_reextraction_duplicate(
    anchor: Anchor,
    *,
    same_transcript_anchors: Iterable[Anchor] | None = None,
) -> Anchor | None:
    """Return a near-duplicate anchor from the same transcript, if any."""
    vector = _as_vector(anchor.embedding)
    if vector is None or not anchor.transcript_id:
        return None
    threshold = _t_dup()
    if same_transcript_anchors is None:
        qs = Anchor.objects.filter(
            transcript_id=anchor.transcript_id,
            doc_type="factual_anchor",
        ).exclude(pk=anchor.pk)
        same_transcript_anchors = list(qs)
    best: Anchor | None = None
    best_score = -1.0
    for other in same_transcript_anchors:
        if other.pk == anchor.pk:
            continue
        if other.run_id == anchor.run_id:
            # Same extraction run: not a re-extraction duplicate.
            continue
        other_vec = _as_vector(other.embedding)
        score = cosine_similarity(vector, other_vec)
        if score is None:
            continue
        if score >= threshold and score > best_score:
            best = other
            best_score = score
    return best


def _recent_storyline_anchors(storyline: Storyline, limit: int = 3) -> list[dict]:
    rows = (
        StorylineAnchor.objects.filter(storyline=storyline, is_active=True)
        .select_related("anchor", "anchor__transcript", "anchor__transcript__category")
        .order_by("-meeting_date", "-id")[:limit]
    )
    out: list[dict] = []
    for link in rows:
        a = link.anchor
        committee = ""
        meeting = ""
        if a.transcript_id and a.transcript:
            meeting = (a.transcript.meeting_date or "").strip()
            category = getattr(a.transcript, "category", None)
            if category is not None:
                committee = (getattr(category, "name", None) or "").strip()
        out.append(
            {
                "anchor_id": a.pk,
                "meeting_date": str(link.meeting_date or meeting or ""),
                "committee": committee,
                "headline": a.anchor_headline or "",
                "text": (a.anchor_text or "")[:280],
                "relation": link.relation,
            }
        )
    return out


def search_storyline_candidates(
    anchor: Anchor,
    *,
    storylines: Sequence[Storyline] | None = None,
) -> list[StorylineCandidate]:
    vector = _as_vector(anchor.embedding)
    if vector is None:
        return []
    floor = _t_floor()
    k = _k_storylines()
    if storylines is None:
        storylines = list(
            Storyline.objects.exclude(status=Storyline.Status.MERGED).order_by(
                "-last_anchor_date", "-id"
            )
        )
    # Preload member best-similarity via active links.
    member_vecs: dict[int, list[list[float]]] = {}
    link_rows = (
        StorylineAnchor.objects.filter(
            storyline_id__in=[s.pk for s in storylines],
            is_active=True,
        )
        .select_related("anchor")
        .only("storyline_id", "anchor_id", "anchor__embedding")
    )
    for link in link_rows:
        vec = _as_vector(getattr(link.anchor, "embedding", None))
        if vec is None:
            continue
        member_vecs.setdefault(link.storyline_id, []).append(vec)

    scored: list[StorylineCandidate] = []
    for storyline in storylines:
        sims: list[float] = []
        sim_c = cosine_similarity(vector, _as_vector(storyline.centroid_embedding))
        if sim_c is not None:
            sims.append(sim_c)
        sim_s = cosine_similarity(vector, _as_vector(storyline.summary_embedding))
        if sim_s is not None:
            sims.append(sim_s)
        for member in member_vecs.get(storyline.pk, []):
            sim_m = cosine_similarity(vector, member)
            if sim_m is not None:
                sims.append(sim_m)
        if not sims:
            continue
        score = max(sims)
        if score < floor:
            continue
        scored.append(
            StorylineCandidate(
                storyline_id=storyline.pk,
                score=score,
                status=storyline.status,
                question=storyline.question,
                summary=storyline.summary,
                current_chapter=storyline.current_chapter,
                sensitivity_tags=list(storyline.sensitivity_tags or []),
                recent_anchors=_recent_storyline_anchors(storyline),
            )
        )
    scored.sort(key=lambda row: row.score, reverse=True)
    return scored[:k]


def search_pool_candidates(
    anchor: Anchor,
    *,
    pool_anchors: Sequence[Anchor] | None = None,
    exclude_ids: set[int] | None = None,
) -> list[PoolCandidate]:
    vector = _as_vector(anchor.embedding)
    if vector is None:
        return []
    floor = _t_floor()
    k = _k_pool()
    exclude = set(exclude_ids or set())
    exclude.add(anchor.pk)
    if pool_anchors is None:
        pool_ids = AnchorStorylineState.objects.filter(
            state=AnchorStorylineState.State.CANDIDATE
        ).values_list("anchor_id", flat=True)
        pool_anchors = list(
            Anchor.objects.filter(pk__in=pool_ids)
            .select_related("transcript", "transcript__category")
            .exclude(pk__in=exclude)
        )
    scored: list[PoolCandidate] = []
    for other in pool_anchors:
        if other.pk in exclude:
            continue
        score = cosine_similarity(vector, _as_vector(other.embedding))
        if score is None or score < floor:
            continue
        meeting = ""
        committee = ""
        if other.transcript_id and other.transcript:
            meeting = (other.transcript.meeting_date or "").strip()
            category = getattr(other.transcript, "category", None)
            if category is not None:
                committee = (getattr(category, "name", None) or "").strip()
        scored.append(
            PoolCandidate(
                anchor_id=other.pk,
                score=score,
                headline=other.anchor_headline or "",
                text=(other.anchor_text or "")[:280],
                meeting_date=meeting,
                committee=committee,
            )
        )
    scored.sort(key=lambda row: row.score, reverse=True)
    return scored[:k]


def build_candidates_for_anchors(
    anchors: Sequence[Anchor],
    *,
    extra_pool: Sequence[Anchor] | None = None,
) -> dict[int, AnchorCandidates]:
    """Build top storyline + pool candidates for each new anchor."""
    storylines = list(
        Storyline.objects.exclude(status=Storyline.Status.MERGED).order_by(
            "-last_anchor_date", "-id"
        )
    )
    pool_ids = list(
        AnchorStorylineState.objects.filter(
            state=AnchorStorylineState.State.CANDIDATE
        ).values_list("anchor_id", flat=True)
    )
    pool_anchors = list(
        Anchor.objects.filter(pk__in=pool_ids).select_related(
            "transcript", "transcript__category"
        )
    )
    if extra_pool:
        seen = {a.pk for a in pool_anchors}
        for row in extra_pool:
            if row.pk not in seen:
                pool_anchors.append(row)
                seen.add(row.pk)

    out: dict[int, AnchorCandidates] = {}
    for anchor in anchors:
        storyline_hits = search_storyline_candidates(anchor, storylines=storylines)
        pool_hits = search_pool_candidates(anchor, pool_anchors=pool_anchors)
        best = None
        scores = [h.score for h in storyline_hits] + [h.score for h in pool_hits]
        if scores:
            best = max(scores)
        out[anchor.pk] = AnchorCandidates(
            anchor=anchor,
            storylines=storyline_hits,
            pool=pool_hits,
            best_similarity=best,
        )
    return out


def group_anchors_by_candidates(
    candidate_map: dict[int, AnchorCandidates],
    *,
    max_group: int = 8,
) -> list[list[int]]:
    """Union-find over new anchors that share top storyline or pool hits."""
    ids = list(candidate_map.keys())
    parent = {i: i for i in ids}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # Pairwise: shared top storyline id, or each is the other's top pool hit.
    for aid, cands in candidate_map.items():
        top_story = {s.storyline_id for s in cands.storylines[:2]}
        top_pool = {p.anchor_id for p in cands.pool[:2]}
        for other_id, other in candidate_map.items():
            if other_id <= aid:
                continue
            other_story = {s.storyline_id for s in other.storylines[:2]}
            if top_story & other_story:
                union(aid, other_id)
                continue
            if other_id in top_pool or aid in {p.anchor_id for p in other.pool[:2]}:
                union(aid, other_id)

    buckets: dict[int, list[int]] = {}
    for aid in ids:
        buckets.setdefault(find(aid), []).append(aid)

    groups: list[list[int]] = []
    for members in buckets.values():
        members.sort()
        for i in range(0, len(members), max_group):
            groups.append(members[i : i + max_group])
    groups.sort(key=lambda g: g[0])
    return groups
