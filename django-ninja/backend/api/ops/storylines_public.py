"""Public read-only storyline timeline for the Phase 2 visual page."""

from __future__ import annotations

from ninja import Router
from ninja.responses import Response

from api.storylines import public_timeline

router = Router(tags=["storylines-public"])


@router.get(
    "/storylines/public/timeline",
    auth=None,
    summary="Public storyline timeline (uncensored)",
)
def public_storyline_timeline(
    request,
    status: str | None = "open,dormant,resolved",
    sensitivity: str | None = None,
):
    """Unauthenticated timeline. Sensitivity-tagged storylines are included (D21)."""
    params = getattr(request, "GET", None) or {}
    from_raw = params.get("from") or params.get("date_from")
    to_raw = params.get("to") or params.get("date_to")
    payload = public_timeline(
        status=status,
        date_from=from_raw,
        date_to=to_raw,
        sensitivity=sensitivity,
    )
    response = Response(payload)
    response["Cache-Control"] = "public, max-age=60"
    return response
