"""Bearer ASGI middleware for the /mcp mount (no staff cookie sessions)."""

from __future__ import annotations

from asgiref.sync import sync_to_async
from django.db import close_old_connections
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from api.client_auth import resolve_bearer_principal

MCP_PRINCIPAL_SCOPE_KEY = "mcp_principal"


def _resolve_bearer(authorization_header: str | None):
    close_old_connections()
    try:
        return resolve_bearer_principal(authorization_header)
    finally:
        close_old_connections()


class BearerAuthMiddleware:
    """Require ``Authorization: Bearer``; stash principal on the ASGI scope."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        principal = await sync_to_async(_resolve_bearer, thread_sensitive=True)(
            headers.get("authorization")
        )
        if principal is None:
            response = JSONResponse(
                {"error": "Unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return

        scope = dict(scope)
        scope[MCP_PRINCIPAL_SCOPE_KEY] = principal
        # Starlette Request.state is backed by scope["state"]
        state = scope.setdefault("state", {})
        if isinstance(state, dict):
            state[MCP_PRINCIPAL_SCOPE_KEY] = principal
        await self.app(scope, receive, send)
