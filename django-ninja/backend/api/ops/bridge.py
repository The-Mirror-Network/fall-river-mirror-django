"""Call route handlers from Django Ninja views."""

from __future__ import annotations

import inspect
import json

from asgiref.sync import async_to_sync
from ninja.errors import HttpError


def deps():
    from app.dependencies import AppDependencies

    return AppDependencies.from_runtime()


def call_handler(fn, **kwargs):
    from django.db import close_old_connections

    # Drop stale connections before a long pipeline run.
    close_old_connections()
    if "deps" not in kwargs:
        kwargs["deps"] = deps()
    result = async_to_sync(fn)(**kwargs) if inspect.iscoroutinefunction(fn) else fn(**kwargs)
    # Transcript and LLM helpers still return a FastAPI JSONResponse on failure.
    from fastapi.responses import JSONResponse

    if isinstance(result, JSONResponse):
        payload = json.loads(result.body)
        if result.status_code >= 400:
            detail = payload.get("detail", payload) if isinstance(payload, dict) else payload
            raise HttpError(result.status_code, detail)
        return payload
    return result
