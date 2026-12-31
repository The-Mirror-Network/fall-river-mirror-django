"""Public read-only storyline timeline for the Phase 2 visual page."""

from __future__ import annotations

from ninja import Router
from ninja.errors import HttpError
from ninja.responses import Response

from api.storylines import public_detail, public_index, public_timeline

router = Router(tags=["storylines-public"])


@router.get(
    "/storylines/public",
    auth=None,
    summary="Public storyline index",
)
def public_storyline_index(request):
    """Titles for the homepage rail and the archive. Merged rows are omitted."""
    response = Response(public_index())
    response["Cache-Control"] = "public, max-age=60"
    return response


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


@router.get(
    "/storylines/public/{slug}",
    auth=None,
    summary="One public storyline",
)
def public_storyline_detail(request, slug: str):
    """Question, summary, and the meetings behind one storyline."""
    payload = public_detail(slug)
    if payload is None:
        raise HttpError(404, "No storyline with that name.")
    response = Response(payload)
    response["Cache-Control"] = "public, max-age=60"
    return response
