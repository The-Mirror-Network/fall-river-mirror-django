"""Authenticated storyline read + manage HTTP endpoints."""

from __future__ import annotations

from ninja import Field, Router, Schema
from ninja.errors import HttpError

from api.client_auth import AuthPrincipal, write_audit
from api.comics_auth import ComicsAuth
from api.models.api_client_token import (
    SCOPE_STORYLINES_MANAGE,
    SCOPE_STORYLINES_READ,
)
from api.storylines import (
    StorylineError,
    attach_anchors_api,
    create_storyline_api,
    detach_anchor_api,
    get_storyline,
    get_storyline_events,
    get_storyline_timeline,
    link_storylines_api,
    list_storylines,
    merge_storylines_api,
    retag_storyline,
    set_storyline_status,
    split_storyline_api,
)

router = Router(tags=["storylines"])


class StatusIn(Schema):
    status: str
    reason: str


class MergeIn(Schema):
    survivor_id: int
    merged_ids: list[int]
    reason: str


class SplitIn(Schema):
    anchor_ids: list[int]
    title: str
    question: str
    reason: str


class LinkIn(Schema):
    to_id: int
    kind: str
    reason: str


class TagsIn(Schema):
    sensitivity_tags: list[str]
    reason: str


class AttachIn(Schema):
    anchor_ids: list[int]
    chapter: int | None = None
    reason: str


class CreateIn(Schema):
    anchor_ids: list[int]
    title: str
    question: str


def _principal(request) -> AuthPrincipal | None:
    auth = getattr(request, "auth", None)
    return auth if isinstance(auth, AuthPrincipal) else None


def _actor(request) -> str:
    principal = _principal(request)
    if principal is None:
        return "manual:unknown"
    return principal.actor_label


def _map_error(exc: StorylineError) -> None:
    raise HttpError(exc.status, str(exc)) from exc


def _audit(
    request,
    *,
    action: str,
    object_id=None,
    success: bool = True,
    status: int = 200,
    error: str = "",
) -> None:
    write_audit(
        principal=_principal(request),
        action=action,
        object_type="storyline",
        object_id=object_id,
        success=success,
        status=status,
        error=error,
        request=request,
    )


@router.get(
    "/storylines",
    response={200: list, 401: dict, 403: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_READ),
    summary="List storylines",
)
def api_list_storylines(
    request,
    status: str | None = None,
    sensitivity: str | None = None,
    since: str | None = None,
    limit: int = 50,
):
    return list_storylines(
        status=status, sensitivity=sensitivity, since=since, limit=limit
    )


@router.get(
    "/storylines/{storyline_id}",
    response={200: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_READ),
    summary="Get one storyline",
)
def api_get_storyline(request, storyline_id: int):
    try:
        return get_storyline(storyline_id)
    except StorylineError as exc:
        _map_error(exc)


@router.get(
    "/storylines/{storyline_id}/timeline",
    response={200: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_READ),
    summary="Storyline timeline",
)
def api_get_timeline(
    request, storyline_id: int, include_linked: bool = True
):
    try:
        return get_storyline_timeline(
            storyline_id, include_linked=include_linked
        )
    except StorylineError as exc:
        _map_error(exc)


@router.get(
    "/storylines/{storyline_id}/events",
    response={200: list, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_READ),
    summary="Storyline event log",
)
def api_get_events(request, storyline_id: int):
    try:
        return get_storyline_events(storyline_id)
    except StorylineError as exc:
        _map_error(exc)


@router.post(
    "/storylines/{storyline_id}/status",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_MANAGE),
    summary="Set storyline status",
)
def api_set_status(request, storyline_id: int, payload: StatusIn):
    try:
        result = set_storyline_status(
            storyline_id,
            status=payload.status,
            reason=payload.reason,
            actor=_actor(request),
        )
        _audit(request, action="POST /api/storylines/status", object_id=storyline_id)
        return result
    except StorylineError as exc:
        _audit(
            request,
            action="POST /api/storylines/status",
            object_id=storyline_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/storylines/merge",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_MANAGE),
    summary="Merge storylines",
)
def api_merge(request, payload: MergeIn):
    try:
        result = merge_storylines_api(
            survivor_id=payload.survivor_id,
            merged_ids=payload.merged_ids,
            reason=payload.reason,
            actor=_actor(request),
        )
        _audit(
            request,
            action="POST /api/storylines/merge",
            object_id=payload.survivor_id,
        )
        return result
    except StorylineError as exc:
        _audit(
            request,
            action="POST /api/storylines/merge",
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/storylines/{storyline_id}/split",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_MANAGE),
    summary="Split storyline",
)
def api_split(request, storyline_id: int, payload: SplitIn):
    try:
        result = split_storyline_api(
            storyline_id,
            anchor_ids=payload.anchor_ids,
            title=payload.title,
            question=payload.question,
            reason=payload.reason,
            actor=_actor(request),
        )
        _audit(request, action="POST /api/storylines/split", object_id=storyline_id)
        return result
    except StorylineError as exc:
        _audit(
            request,
            action="POST /api/storylines/split",
            object_id=storyline_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/storylines/{storyline_id}/links",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_MANAGE),
    summary="Link storylines",
)
def api_link(request, storyline_id: int, payload: LinkIn):
    try:
        result = link_storylines_api(
            storyline_id,
            to_id=payload.to_id,
            kind=payload.kind,
            reason=payload.reason,
            actor=_actor(request),
        )
        _audit(request, action="POST /api/storylines/links", object_id=storyline_id)
        return result
    except StorylineError as exc:
        _audit(
            request,
            action="POST /api/storylines/links",
            object_id=storyline_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/storylines/{storyline_id}/tags",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_MANAGE),
    summary="Retag storyline sensitivity",
)
def api_retag(request, storyline_id: int, payload: TagsIn):
    try:
        result = retag_storyline(
            storyline_id,
            sensitivity_tags=payload.sensitivity_tags,
            reason=payload.reason,
            actor=_actor(request),
        )
        _audit(request, action="POST /api/storylines/tags", object_id=storyline_id)
        return result
    except StorylineError as exc:
        _audit(
            request,
            action="POST /api/storylines/tags",
            object_id=storyline_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/storylines/{storyline_id}/anchors",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_MANAGE),
    summary="Attach anchors to storyline",
)
def api_attach(request, storyline_id: int, payload: AttachIn):
    try:
        result = attach_anchors_api(
            storyline_id,
            anchor_ids=payload.anchor_ids,
            chapter=payload.chapter,
            reason=payload.reason,
            actor=_actor(request),
        )
        _audit(request, action="POST /api/storylines/anchors", object_id=storyline_id)
        return result
    except StorylineError as exc:
        _audit(
            request,
            action="POST /api/storylines/anchors",
            object_id=storyline_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.delete(
    "/storylines/{storyline_id}/anchors/{anchor_id}",
    response={200: dict, 400: dict, 401: dict, 403: dict, 404: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_MANAGE),
    summary="Detach anchor from storyline",
)
def api_detach(request, storyline_id: int, anchor_id: int, reason: str = ""):
    try:
        result = detach_anchor_api(
            storyline_id,
            anchor_id,
            reason=reason or "Detached via API",
            actor=_actor(request),
        )
        _audit(
            request,
            action="DELETE /api/storylines/anchors",
            object_id=storyline_id,
        )
        return result
    except StorylineError as exc:
        _audit(
            request,
            action="DELETE /api/storylines/anchors",
            object_id=storyline_id,
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)


@router.post(
    "/storylines",
    response={200: dict, 400: dict, 401: dict, 403: dict},
    auth=ComicsAuth(SCOPE_STORYLINES_MANAGE),
    summary="Create storyline by hand",
)
def api_create(request, payload: CreateIn):
    try:
        result = create_storyline_api(
            anchor_ids=payload.anchor_ids,
            title=payload.title,
            question=payload.question,
            actor=_actor(request),
        )
        _audit(
            request,
            action="POST /api/storylines",
            object_id=result.get("id"),
        )
        return result
    except StorylineError as exc:
        _audit(
            request,
            action="POST /api/storylines",
            success=False,
            status=exc.status,
            error=str(exc),
        )
        _map_error(exc)
