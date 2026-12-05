"""Comic create / review / publish HTTP endpoints."""

from __future__ import annotations

from ninja import Field, Router, Schema
from ninja.errors import HttpError
from pydantic import ConfigDict

from api.comics import (
    ComicPublishError,
    approve_run,
    create_run,
    draw_run,
    list_runs,
    publish_rats_and_chickens,
    publish_run,
    reject_run,
    revise_run,
    run_to_api_dict,
    verify_preview_token,
)
from api.comics_auth import ComicsAuth
from django.http import HttpResponse

router = Router(tags=["comics"], auth=ComicsAuth())

CREATE_COMIC_EXAMPLE = {"no_image": False}


class CreateComicIn(Schema):
    """Optional inputs for generating this week's Rats and Chickens strip."""

    model_config = ConfigDict(json_schema_extra={"example": CREATE_COMIC_EXAMPLE})

    from_id: int | None = Field(
        default=None,
        examples=[None],
        description="Build from one news article by database id instead of recent anchors.",
    )
    from_slug: str | None = Field(
        default=None,
        examples=[None],
        description="Build from one news article by slug instead of recent anchors.",
    )
    no_image: bool = Field(
        default=False,
        examples=[False],
        description="Skip drawing panel images (text-only strip; much faster).",
    )


class CreateComicOut(Schema):
    run_id: int
    id: int | None = None
    slug: str | None = None
    url: str | None = None
    title: str
    status: str
    series: str | None = None
    image: bool = False
    panel_count: int = 0
    panels: list[dict] | None = None
    storyline: dict | None = None
    script: dict | None = None
    error: str | None = None
    created_at: str | None = None


class CreateRunIn(Schema):
    series: str = Field(default="rats-and-chickens")
    from_id: int | None = None
    from_slug: str | None = None
    draw: bool = True


class ReviseIn(Schema):
    feedback: str
    panels: list[int] | None = None


class DrawIn(Schema):
    panels: list[int] | None = None


class RejectIn(Schema):
    reason: str = ""


class PublishIn(Schema):
    run_id: int


def _map_error(exc: ComicPublishError) -> None:
    raise HttpError(exc.status, str(exc)) from exc


def _create_comic(payload: CreateComicIn) -> dict:
    try:
        return publish_rats_and_chickens(
            from_id=payload.from_id,
            from_slug=payload.from_slug,
            no_image=payload.no_image,
        )
    except ComicPublishError as exc:
        _map_error(exc)


@router.post(
    "/comics",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 503: dict},
    summary="Create this week's comic (stops at in_review)",
)
def create_comic(request, payload: CreateComicIn):
    """Generate a Rats and Chickens run from recent anchors (or one article).

    Requires staff session or ``X-Comics-Service-Key``. Does not publish —
    the run stops at ``in_review`` (or ``draft`` when ``no_image`` is true).
    """
    return _create_comic(payload)


@router.post(
    "/comics/rats-and-chickens",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 503: dict},
    summary="Create Rats and Chickens strip (alias)",
    include_in_schema=False,
)
def create_rats_and_chickens(request, payload: CreateComicIn):
    """Alias for ``POST /api/comics``."""
    return _create_comic(payload)


@router.post(
    "/comics/runs",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 503: dict},
    summary="Create a comic run",
)
def post_create_run(request, payload: CreateRunIn):
    try:
        run = create_run(
            payload.series,
            from_id=payload.from_id,
            from_slug=payload.from_slug,
            draw=payload.draw,
        )
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _map_error(exc)


@router.get(
    "/comics/runs",
    response={200: list[dict], 401: dict, 403: dict},
    summary="List comic runs (review queue)",
)
def get_runs(request, status: str = "in_review", limit: int = 10):
    """Review queue. Default ``status=in_review``, newest first, ``limit`` max 50."""
    return list_runs(status=status, limit=limit)


@router.get(
    "/comics/runs/{run_id}",
    response={200: dict, 401: dict, 403: dict, 404: dict},
    summary="Get a comic run",
)
def get_run(request, run_id: int):
    from api.comics import _get_run

    try:
        return run_to_api_dict(_get_run(run_id))
    except ComicPublishError as exc:
        _map_error(exc)


@router.post(
    "/comics/runs/{run_id}/revise",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 409: dict, 503: dict},
    summary="Revise a comic run script",
)
def post_revise(request, run_id: int, payload: ReviseIn):
    try:
        run = revise_run(run_id, payload.feedback, panels=payload.panels)
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _map_error(exc)


@router.post(
    "/comics/runs/{run_id}/draw",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 409: dict, 503: dict},
    summary="Draw or redraw panels for a comic run",
)
def post_draw(request, run_id: int, payload: DrawIn = None):
    try:
        panels = payload.panels if payload is not None else None
        run = draw_run(run_id, panels=panels)
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _map_error(exc)


@router.post(
    "/comics/runs/{run_id}/approve",
    response={200: dict, 401: dict, 403: dict, 404: dict, 409: dict},
    summary="Approve a comic run",
)
def post_approve(request, run_id: int):
    try:
        user = request.user if getattr(request.user, "is_authenticated", False) else None
        run = approve_run(run_id, user=user)
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _map_error(exc)


@router.post(
    "/comics/runs/{run_id}/reject",
    response={200: dict, 401: dict, 403: dict, 404: dict, 409: dict},
    summary="Reject a comic run",
)
def post_reject(request, run_id: int, payload: RejectIn = None):
    try:
        reason = payload.reason if payload is not None else ""
        user = request.user if getattr(request.user, "is_authenticated", False) else None
        run = reject_run(run_id, reason=reason, user=user)
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _map_error(exc)


@router.post(
    "/comics/publish",
    response={200: dict, 401: dict, 403: dict, 404: dict, 409: dict, 503: dict},
    summary="Publish an approved comic run",
)
def post_publish(request, payload: PublishIn):
    try:
        return publish_run(payload.run_id)
    except ComicPublishError as exc:
        _map_error(exc)


@router.get(
    "/comics/preview/{token}/{panel}.png",
    auth=None,
    summary="Signed preview image for a comic run panel",
    include_in_schema=False,
)
def get_preview(request, token: str, panel: int):
    """Token-gated panel image. Wrong/expired token → 404 (no existence leak)."""
    run = verify_preview_token(token)
    if run is None:
        raise HttpError(404, "Not found")
    from api.models import ComicRunPanel

    link = (
        ComicRunPanel.objects.filter(
            run=run, panel_index=panel, is_selected=True
        )
        .select_related("art")
        .first()
    )
    if link is None or link.art is None or not link.art.image_data:
        raise HttpError(404, "Not found")
    return HttpResponse(link.art.image_data, content_type="image/png")
