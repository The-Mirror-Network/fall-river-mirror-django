"""LLM adjudication for the storyline desk."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from django.conf import settings

from api.models.storyline import SENSITIVITY_TAG_SET
from app.agent_kit.agents.storyline_desk.candidates import AnchorCandidates
from app.data.enum_classes import (
    DEFAULT_MODEL_FOR_PROVIDER,
    GeminiModel,
    TextLLMProvider,
    XaiModel,
)

logger = logging.getLogger(__name__)

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)

ACTIONS = frozenset({"assign", "create", "candidate"})
RELATIONS = frozenset(
    {"opens", "continues", "escalates", "resolves", "reopens", "contradicts"}
)
STRUCTURAL = frozenset(
    {"none", "reopen", "resolve", "parent_child", "split", "merge", ""}
)


@dataclass
class AdjudicationDecision:
    anchor_id: int
    action: str
    storyline_id: int | None = None
    pool_anchor_ids: list[int] = field(default_factory=list)
    relation: str = "continues"
    structural: str = "none"
    related_storyline_ids: list[int] = field(default_factory=list)
    new_storyline: dict = field(default_factory=dict)
    updated_summary: str = ""
    added_sensitivity_tags: list[str] = field(default_factory=list)
    reason: str = ""
    confidence: float = 0.0
    parked: bool = False
    error: str = ""


def _context_dir() -> Path:
    return Path(__file__).resolve().parent / "context_files"


def load_system_instructions() -> str:
    path = (
        _context_dir()
        / "system_instructions"
        / "storyline_desk_adjudicator_system_instructions.md"
    )
    return path.read_text(encoding="utf-8")


def load_user_prompt_template() -> str:
    path = (
        _context_dir()
        / "user_prompts"
        / "storyline_desk_adjudicator_user_prompt.md"
    )
    return path.read_text(encoding="utf-8")


def resolve_desk_llm() -> tuple[TextLLMProvider, Any]:
    """Resolve desk provider/model from settings.

    When ``STORYLINE_DESK_MODEL`` is unset, use
    ``DEFAULT_MODEL_FOR_PROVIDER[TextLLMProvider.GEMINI]`` so the desk follows
    the shared Gemini default (set by the separate extractor PR).
    """
    provider_raw = (
        getattr(settings, "STORYLINE_DESK_PROVIDER", "gemini") or "gemini"
    ).strip().lower()
    model_raw = (getattr(settings, "STORYLINE_DESK_MODEL", "") or "").strip()

    if provider_raw == "xai":
        provider = TextLLMProvider.XAI
        if model_raw:
            return provider, XaiModel(model_raw)
        return provider, DEFAULT_MODEL_FOR_PROVIDER[TextLLMProvider.XAI]

    provider = TextLLMProvider.GEMINI
    if model_raw:
        return provider, GeminiModel(model_raw)
    return provider, DEFAULT_MODEL_FOR_PROVIDER[TextLLMProvider.GEMINI]


def _anchor_block(cands: AnchorCandidates) -> str:
    a = cands.anchor
    meeting = ""
    committee = ""
    if a.transcript_id and a.transcript:
        meeting = (a.transcript.meeting_date or "").strip()
        category = getattr(a.transcript, "category", None)
        if category is not None:
            committee = (getattr(category, "name", None) or "").strip()
    lines = [
        f"NEW ANCHOR id={a.pk}",
        f"  meeting_date: {meeting}",
        f"  committee: {committee}",
        f"  headline: {a.anchor_headline or ''}",
        f"  text: {a.anchor_text or ''}",
        f"  has_official_vote: {bool(a.has_official_vote)}",
        f"  roll_call_type: {a.roll_call_type or 'none'}",
        f"  caveat: {a.fact_check_note or ''}",
        "  storyline_candidates:",
    ]
    if not cands.storylines:
        lines.append("    (none)")
    for s in cands.storylines:
        lines.append(
            f"    - id={s.storyline_id} status={s.status} chapter={s.current_chapter} "
            f"score={s.score:.3f} tags={s.sensitivity_tags}"
        )
        lines.append(f"      question: {s.question}")
        lines.append(f"      summary: {s.summary}")
        for recent in s.recent_anchors:
            lines.append(
                f"      recent: [{recent.get('meeting_date')}] "
                f"{recent.get('headline')} — {recent.get('text')}"
            )
    lines.append("  pool_candidates:")
    if not cands.pool:
        lines.append("    (none)")
    for p in cands.pool:
        lines.append(
            f"    - id={p.anchor_id} score={p.score:.3f} "
            f"[{p.meeting_date}] ({p.committee}) {p.headline} — {p.text}"
        )
    return "\n".join(lines)


def build_user_prompt(candidate_map: dict[int, AnchorCandidates]) -> str:
    template = load_user_prompt_template()
    payload = "\n\n".join(_anchor_block(cands) for cands in candidate_map.values())
    return template.replace("{payload}", payload)


def _parse_json(raw: str) -> dict | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    match = _JSON_BLOCK.search(text)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _normalize_tags(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        tag = item.strip()
        if tag in SENSITIVITY_TAG_SET and tag not in out:
            out.append(tag)
    return out


def validate_decision(
    raw: dict,
    *,
    candidate_map: dict[int, AnchorCandidates],
    confidence_floor: float,
) -> AdjudicationDecision | None:
    try:
        anchor_id = int(raw.get("anchor_id"))
    except (TypeError, ValueError):
        return None
    cands = candidate_map.get(anchor_id)
    if cands is None:
        return AdjudicationDecision(
            anchor_id=anchor_id,
            action="candidate",
            error="anchor not in this adjudication batch",
            parked=True,
        )

    action = str(raw.get("action") or "candidate").strip().lower()
    if action not in ACTIONS:
        action = "candidate"
    relation = str(raw.get("relation") or "continues").strip().lower()
    if relation not in RELATIONS:
        relation = "continues"
    structural = str(raw.get("structural") or "none").strip().lower()
    if structural not in STRUCTURAL:
        structural = "none"
    if structural == "":
        structural = "none"

    storyline_ids = {s.storyline_id for s in cands.storylines}
    pool_ids = {p.anchor_id for p in cands.pool}
    # Also allow other new anchors in this batch as pool partners for create.
    batch_ids = set(candidate_map.keys()) - {anchor_id}
    allowed_pool = pool_ids | batch_ids

    storyline_id = raw.get("storyline_id")
    if storyline_id in (None, "", 0, "0"):
        storyline_id = None
    else:
        try:
            storyline_id = int(storyline_id)
        except (TypeError, ValueError):
            return AdjudicationDecision(
                anchor_id=anchor_id,
                action="candidate",
                error="invented storyline_id",
                parked=True,
            )
        if storyline_id not in storyline_ids and action == "assign":
            return AdjudicationDecision(
                anchor_id=anchor_id,
                action="candidate",
                error="storyline_id not in candidates",
                parked=True,
            )

    pool_anchor_ids: list[int] = []
    for item in raw.get("pool_anchor_ids") or []:
        try:
            pid = int(item)
        except (TypeError, ValueError):
            continue
        if pid in allowed_pool and pid not in pool_anchor_ids:
            pool_anchor_ids.append(pid)

    related: list[int] = []
    for item in raw.get("related_storyline_ids") or []:
        try:
            rid = int(item)
        except (TypeError, ValueError):
            continue
        if rid in storyline_ids or rid == storyline_id:
            related.append(rid)

    new_storyline = raw.get("new_storyline") or {}
    if not isinstance(new_storyline, dict):
        new_storyline = {}
    new_storyline = {
        "title": str(new_storyline.get("title") or "").strip(),
        "question": str(new_storyline.get("question") or "").strip(),
        "summary": str(new_storyline.get("summary") or "").strip(),
        "cast": new_storyline.get("cast")
        if isinstance(new_storyline.get("cast"), list)
        else [],
        "sensitivity_tags": _normalize_tags(new_storyline.get("sensitivity_tags")),
    }

    added_tags = _normalize_tags(raw.get("added_sensitivity_tags"))
    try:
        confidence = float(raw.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0

    # Structural constraints.
    status_by_id = {s.storyline_id: s.status for s in cands.storylines}
    if structural == "reopen":
        if storyline_id is None or status_by_id.get(storyline_id) != "resolved":
            structural = "none"
            if action == "assign":
                # Invalid reopen → park.
                return AdjudicationDecision(
                    anchor_id=anchor_id,
                    action="candidate",
                    error="reopen only allowed on resolved storyline",
                    confidence=confidence,
                    parked=True,
                )
    if structural == "resolve":
        if storyline_id is None or status_by_id.get(storyline_id) not in {
            "open",
            "dormant",
        }:
            structural = "none"

    decision = AdjudicationDecision(
        anchor_id=anchor_id,
        action=action,
        storyline_id=storyline_id,
        pool_anchor_ids=pool_anchor_ids,
        relation=relation,
        structural=structural,
        related_storyline_ids=related,
        new_storyline=new_storyline,
        updated_summary=str(raw.get("updated_summary") or "").strip(),
        added_sensitivity_tags=added_tags,
        reason=str(raw.get("reason") or "").strip(),
        confidence=confidence,
    )
    if confidence < confidence_floor and action != "candidate":
        decision.parked = True
        decision.error = "low confidence"
    if action == "create":
        if not new_storyline.get("question") or not new_storyline.get("title"):
            decision.parked = True
            decision.error = "create missing title/question"
        if not pool_anchor_ids and not any(
            other != anchor_id for other in candidate_map
        ):
            # create with only this anchor is invalid (born at two) unless
            # pool partners were provided; park for review.
            if not pool_anchor_ids:
                decision.parked = True
                decision.error = "create requires a second anchor"
    return decision


def adjudicate(
    candidate_map: dict[int, AnchorCandidates],
    *,
    llm=None,
    confidence_floor: float | None = None,
) -> tuple[list[AdjudicationDecision], dict]:
    """One LLM call for the given anchors. Returns decisions + usage stats."""
    floor = confidence_floor
    if floor is None:
        floor = float(getattr(settings, "STORYLINE_CONFIDENCE_FLOOR", 0.5))

    # Anchors with no candidates at all skip the LLM.
    needs_llm: dict[int, AnchorCandidates] = {}
    auto: list[AdjudicationDecision] = []
    for aid, cands in candidate_map.items():
        if not cands.storylines and not cands.pool:
            auto.append(
                AdjudicationDecision(
                    anchor_id=aid,
                    action="candidate",
                    confidence=1.0,
                    reason="No candidates above T_floor",
                )
            )
        else:
            needs_llm[aid] = cands

    usage = {
        "llm_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "thinking_tokens": 0,
    }
    if not needs_llm:
        return auto, usage

    if llm is None:
        from app.agent_kit.utility_classes.llm_text_query import LLMTextQuery

        provider, model = resolve_desk_llm()
        llm = LLMTextQuery(provider, model)
        thinking = (
            getattr(settings, "STORYLINE_DESK_THINKING_LEVEL", "low") or "low"
        ).strip()
        if hasattr(llm, "gemini_thinking_level"):
            llm.gemini_thinking_level = thinking

    system = load_system_instructions()
    user = build_user_prompt(needs_llm)
    raw = llm.get_raw_response(system, user)
    usage["llm_calls"] = 1
    total = getattr(llm, "usage_total", None) or {}
    usage["input_tokens"] = int(total.get("input_tokens") or total.get("prompt_tokens") or 0)
    usage["output_tokens"] = int(
        total.get("output_tokens") or total.get("completion_tokens") or 0
    )
    usage["thinking_tokens"] = int(total.get("thinking_tokens") or 0)

    if not isinstance(raw, str):
        # JSONResponse error from LLM helper.
        for aid in needs_llm:
            auto.append(
                AdjudicationDecision(
                    anchor_id=aid,
                    action="candidate",
                    parked=False,
                    error="llm error; left pending",
                )
            )
        # Signal caller to leave pending by using error marker.
        return auto, usage

    parsed = _parse_json(raw)
    if parsed is None:
        # Retry once.
        raw2 = llm.get_raw_response(system, user + "\n\nReturn valid JSON only.")
        usage["llm_calls"] += 1
        total = getattr(llm, "usage_total", None) or {}
        usage["input_tokens"] = int(
            total.get("input_tokens") or total.get("prompt_tokens") or 0
        )
        usage["output_tokens"] = int(
            total.get("output_tokens") or total.get("completion_tokens") or 0
        )
        if isinstance(raw2, str):
            parsed = _parse_json(raw2)

    if parsed is None:
        for aid in needs_llm:
            auto.append(
                AdjudicationDecision(
                    anchor_id=aid,
                    action="candidate",
                    error="invalid llm json; left pending",
                )
            )
        return auto, usage

    decisions_raw = parsed.get("decisions")
    if not isinstance(decisions_raw, list):
        decisions_raw = []

    seen: set[int] = set()
    for row in decisions_raw:
        if not isinstance(row, dict):
            continue
        decision = validate_decision(
            row, candidate_map=needs_llm, confidence_floor=floor
        )
        if decision is None:
            continue
        auto.append(decision)
        seen.add(decision.anchor_id)

    for aid in needs_llm:
        if aid not in seen:
            auto.append(
                AdjudicationDecision(
                    anchor_id=aid,
                    action="candidate",
                    reason="No decision returned for anchor",
                    confidence=0.0,
                )
            )
    return auto, usage
