"""Call leftover FastAPI handlers from Django Ninja views."""

from __future__ import annotations

import inspect
import json

from asgiref.sync import async_to_sync
from django.http import HttpResponse
from ninja.errors import HttpError

WP_GONE = "WordPress is not a write target. Pipeline writes to this Postgres."


def deps():
    from app.dependencies import AppDependencies

    return AppDependencies.from_runtime()


def call_handler(fn, **kwargs):
    from django.db import close_old_connections
    from fastapi import HTTPException
    from fastapi.responses import JSONResponse, Response as FastAPIResponse

    # Drop stale connections before a long pipeline run.
    close_old_connections()
    if "deps" not in kwargs:
        kwargs["deps"] = deps()
    try:
        # Handlers are sync so Django ORM stays on this request thread.
        result = (
            async_to_sync(fn)(**kwargs) if inspect.iscoroutinefunction(fn) else fn(**kwargs)
        )
    except HTTPException as exc:
        raise HttpError(exc.status_code, exc.detail) from exc
    if isinstance(result, JSONResponse):
        payload = json.loads(result.body)
        if result.status_code >= 400:
            detail = payload.get("detail", payload) if isinstance(payload, dict) else payload
            raise HttpError(result.status_code, detail)
        return payload
    if isinstance(result, FastAPIResponse):
        return HttpResponse(
            result.body,
            content_type=result.media_type or "application/octet-stream",
            status=result.status_code,
        )
    return result


def wordpress_gone():
    raise HttpError(410, WP_GONE)
