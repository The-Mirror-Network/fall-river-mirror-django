"""Comic create / review / publish HTTP endpoints."""

from __future__ import annotations

from ninja import Field, Router, Schema
from ninja.errors import HttpError
from pydantic import ConfigDict

from api.client_auth import AuthPrincipal, write_audit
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
from api.models.api_client_token import (
    SCOPE_COMICS_CREATE,
    SCOPE_COMICS_PUBLISH,
    SCOPE_COMICS_READ,
    SCOPE_COMICS_REVIEW,
)
from django.http import HttpResponse

router = Router(tags=["comics"])

CREATE_COMIC_EXAMPLE = {"no_image": False}


class CreateComicIn(Schema):
    """Optional inputs for generating a Rats and Chickens strip from a storyline."""

    model_config = ConfigDict(json_schema_extra={"example": CREATE_COMIC_EXAMPLE})

    storyline_id: int | None = Field(
        default=None,
        examples=[None],
        description="Desk storyline id. When omitted, picks a recent open storyline.",
    )
    allow_sensitive: bool = Field(
        default=False,
        examples=[False],
        description="Allow a sensitivity-tagged storyline (Ronald override).",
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
    storyline_id: int | None = None
    allow_sensitive: bool = False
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


def _principal(request) -> AuthPrincipal | None:
    auth = getattr(request, "auth", None)
    return auth if isinstance(auth, AuthPrincipal) else None


def _actor_and_user(request):
    principal = _principal(request)
    if principal is None:
        return None, None
    user = principal.user if principal.kind == "staff" else None
    return principal.actor_label, user


def _audit_write(
    request,
    *,
    action: str,
    object_type: str = "",
    object_id=None,
    success: bool = True,
    status: int = 200,
    error: str = "",
) -> None:
    write_audit(
        principal=_principal(request),
        action=action,
        object_type=object_type,
        object_id=object_id,
        success=success,
        status=status,
        error=error,
        request=request,
    )


def _create_comic(payload: CreateComicIn) -> dict:
    try:
        return publish_rats_and_chickens(
            storyline_id=payload.storyline_id,
            allow_sensitive=payload.allow_sensitive,
            no_image=payload.no_image,
        )
    except ComicPublishError as exc:
        _map_error(exc)


@router.post(
    "/comics",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 409: dict, 503: dict},
    auth=ComicsAuth(SCOPE_COMICS_CREATE),
    summary="Create this week's comic (stops at in_review)",
)
def create_comic(request, payload: CreateComicIn):
    """Generate a Rats and Chickens run from one desk storyline.

    Auth: ``Authorization: Bearer <token>`` (scope ``comics:create``),
    ``X-Comics-Service-Key``, or staff session. Does not publish —
    the run stops at ``in_review`` (or ``draft`` when ``no_image`` is true).
    """
    try:
        result = _create_comic(payload)
        _audit_write(
            request,
            action="POST /api/comics",
            object_type="comic_run",
            object_id=result.get("run_id"),
            success=True,
            status=200,
        )
        return result
    except HttpError as exc:
        _audit_write(
            request,
            action="POST /api/comics",
            object_type="comic_run",
            success=False,
            status=exc.status_code,
            error=str(exc),
        )
        raise


@router.post(
    "/comics/rats-and-chickens",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 503: dict},
    auth=ComicsAuth(SCOPE_COMICS_CREATE),
    summary="Create Rats and Chickens strip (alias)",
    include_in_schema=False,
)
def create_rats_and_chickens(request, payload: CreateComicIn):
    """Alias for ``POST /api/comics``."""
    try:
        result = _create_comic(payload)
        _audit_write(
            request,
            action="POST /api/comics/rats-and-chickens",
            object_type="comic_run",
            object_id=result.get("run_id"),
            success=True,
            status=200,
        )
        return result
    except HttpError as exc:
        _audit_write(
            request,
            action="POST /api/comics/rats-and-chickens",
            object_type="comic_run",
            success=False,
            status=exc.status_code,
            error=str(exc),
        )
        raise


@router.post(
    "/comics/runs",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 503: dict},
    auth=ComicsAuth(SCOPE_COMICS_CREATE),
    summary="Create a comic run",
)
def post_create_run(request, payload: CreateRunIn):
    try:
        run = create_run(
            payload.series,
            storyline_id=payload.storyline_id,
            allow_sensitive=payload.allow_sensitive,
            draw=payload.draw,
        )
        result = run_to_api_dict(run)
        _audit_write(
            request,
            action="POST /api/comics/runs",
            object_type="comic_run",
            object_id=run.pk,
            success=True,
            status=200,
        )
        return result
    except ComicPublishError as exc:
        _audit_write(
            request,
            action="POST /api/comics/runs",
            object_type="comic_run",
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.get(
    "/comics/runs",
    response={200: list[dict], 401: dict, 403: dict},
    auth=ComicsAuth(SCOPE_COMICS_READ),
    summary="List comic runs (review queue)",
)
def get_runs(request, status: str = "in_review", limit: int = 10):
    """Review queue. Default ``status=in_review``, newest first, ``limit`` max 50."""
    return list_runs(status=status, limit=limit)


@router.get(
    "/comics/runs/{run_id}",
    response={200: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_COMICS_READ),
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
    auth=ComicsAuth(SCOPE_COMICS_REVIEW),
    summary="Revise a comic run script",
)
def post_revise(request, run_id: int, payload: ReviseIn):
    try:
        run = revise_run(run_id, payload.feedback, panels=payload.panels)
        _audit_write(
            request,
            action=f"POST /api/comics/runs/{run_id}/revise",
            object_type="comic_run",
            object_id=run_id,
            success=True,
            status=200,
        )
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _audit_write(
            request,
            action=f"POST /api/comics/runs/{run_id}/revise",
            object_type="comic_run",
            object_id=run_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/comics/runs/{run_id}/draw",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict, 409: dict, 503: dict},
    auth=ComicsAuth(SCOPE_COMICS_REVIEW),
    summary="Draw or redraw panels for a comic run",
)
def post_draw(request, run_id: int, payload: DrawIn = None):
    try:
        panels = payload.panels if payload is not None else None
        run = draw_run(run_id, panels=panels)
        _audit_write(
            request,
            action=f"POST /api/comics/runs/{run_id}/draw",
            object_type="comic_run",
            object_id=run_id,
            success=True,
            status=200,
        )
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _audit_write(
            request,
            action=f"POST /api/comics/runs/{run_id}/draw",
            object_type="comic_run",
            object_id=run_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/comics/runs/{run_id}/approve",
    response={200: dict, 401: dict, 403: dict, 404: dict, 409: dict},
    auth=ComicsAuth(SCOPE_COMICS_REVIEW),
    summary="Approve a comic run",
)
def post_approve(request, run_id: int):
    actor, user = _actor_and_user(request)
    try:
        run = approve_run(run_id, user=user, actor=actor)
        _audit_write(
            request,
            action=f"POST /api/comics/runs/{run_id}/approve",
            object_type="comic_run",
            object_id=run_id,
            success=True,
            status=200,
        )
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _audit_write(
            request,
            action=f"POST /api/comics/runs/{run_id}/approve",
            object_type="comic_run",
            object_id=run_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/comics/runs/{run_id}/reject",
    response={200: dict, 401: dict, 403: dict, 404: dict, 409: dict},
    auth=ComicsAuth(SCOPE_COMICS_REVIEW),
    summary="Reject a comic run",
)
def post_reject(request, run_id: int, payload: RejectIn = None):
    actor, user = _actor_and_user(request)
    try:
        reason = payload.reason if payload is not None else ""
        run = reject_run(run_id, reason=reason, user=user, actor=actor)
        _audit_write(
            request,
            action=f"POST /api/comics/runs/{run_id}/reject",
            object_type="comic_run",
            object_id=run_id,
            success=True,
            status=200,
        )
        return run_to_api_dict(run)
    except ComicPublishError as exc:
        _audit_write(
            request,
            action=f"POST /api/comics/runs/{run_id}/reject",
            object_type="comic_run",
            object_id=run_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/comics/publish",
    response={200: dict, 401: dict, 403: dict, 404: dict, 409: dict, 503: dict},
    auth=ComicsAuth(SCOPE_COMICS_PUBLISH),
    summary="Publish an approved comic run",
)
def post_publish(request, payload: PublishIn):
    try:
        result = publish_run(payload.run_id)
        _audit_write(
            request,
            action="POST /api/comics/publish",
            object_type="comic_run",
            object_id=payload.run_id,
            success=True,
            status=200,
        )
        return result
    except ComicPublishError as exc:
        _audit_write(
            request,
            action="POST /api/comics/publish",
            object_type="comic_run",
            object_id=payload.run_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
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
