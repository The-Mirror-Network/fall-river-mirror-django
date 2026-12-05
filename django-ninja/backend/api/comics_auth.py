"""Auth for comic write and run-metadata endpoints."""

from __future__ import annotations

from typing import Any, Optional

from django.http import HttpRequest
from ninja.errors import HttpError
from ninja.security.base import AuthBase

from api.client_auth import resolve_http_principal, require_scopes, write_audit


class ComicsAuth(AuthBase):
    """Bearer ApiClientToken, ``X-Comics-Service-Key``, or staff session.

    OpenAPI documents the Bearer scheme; the service-key header remains
    accepted and is described on each route.
    """

    openapi_type: str = "http"
    openapi_scheme: str = "bearer"

    def __init__(self, *required_scopes: str):
        self.required_scopes = tuple(required_scopes)

    def __call__(self, request: HttpRequest) -> Optional[Any]:
        principal = resolve_http_principal(request, allow_staff=True)
        if principal is None:
            return None
        if self.required_scopes:
            try:
                require_scopes(principal, *self.required_scopes)
            except HttpError as exc:
                if exc.status_code == 403:
                    # Auth-layer denials never reach the view; still audit writes.
                    write_audit(
                        principal=principal,
                        action=f"{request.method} {request.path}",
                        success=False,
                        status=403,
                        error=str(exc),
                        request=request,
                    )
                raise
        return principal
