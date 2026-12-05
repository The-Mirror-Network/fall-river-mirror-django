"""Auth for comic write and run-metadata endpoints."""

from __future__ import annotations

import secrets
from typing import Any, Optional

from django.conf import settings
from django.http import HttpRequest
from ninja.errors import HttpError
from ninja.security.base import AuthBase


class ComicsAuth(AuthBase):
    """Staff session or ``X-Comics-Service-Key`` (either credential is enough)."""

    openapi_type: str = "apiKey"
    openapi_in: str = "header"
    openapi_name: str = "X-Comics-Service-Key"

    def __call__(self, request: HttpRequest) -> Optional[Any]:
        key = request.headers.get("X-Comics-Service-Key")
        expected = (getattr(settings, "COMICS_SERVICE_KEY", None) or "").strip()
        if expected and key:
            if secrets.compare_digest(key.strip(), expected):
                return "comics-service"
            # Wrong key: fall through so a valid staff session can still succeed.
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            if getattr(user, "is_staff", False):
                return user
            raise HttpError(403, "Staff only")
        return None
