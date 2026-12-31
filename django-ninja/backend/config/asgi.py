"""ASGI entry: Django + MCP Streamable HTTP at /mcp."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.core.asgi import get_asgi_application

# Django ASGI app must be created before importing modules that touch models.
django_app = get_asgi_application()

from starlette.applications import Starlette  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import RedirectResponse  # noqa: E402
from starlette.routing import Mount, Route  # noqa: E402
from starlette.types import ASGIApp, Receive, Scope, Send  # noqa: E402

from api.mcp_auth import BearerAuthMiddleware  # noqa: E402
from api.mcp_server import build_mcp_asgi_app, mcp  # noqa: E402

mcp_app = build_mcp_asgi_app()


class EnsureMountedRootPath:
    """Normalize empty mount path to ``/`` for the MCP Streamable HTTP app."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path", "") == "":
            scope = dict(scope)
            scope["path"] = "/"
        await self.app(scope, receive, send)


async def redirect_mcp_root(_request: Request) -> RedirectResponse:
    """Starlette ``Mount("/mcp")`` does not match bare ``/mcp``.

    Official MCP clients follow same-origin 307/308 trailing-slash redirects.
    """
    return RedirectResponse(url="/mcp/", status_code=307)


@asynccontextmanager
async def lifespan(_app: Starlette) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


application = Starlette(
    routes=[
        Route(
            "/mcp",
            endpoint=redirect_mcp_root,
            methods=["GET", "POST", "DELETE", "HEAD"],
        ),
        Mount(
            "/mcp",
            app=BearerAuthMiddleware(EnsureMountedRootPath(mcp_app)),
        ),
        Mount("/", app=django_app),
    ],
    lifespan=lifespan,
)
