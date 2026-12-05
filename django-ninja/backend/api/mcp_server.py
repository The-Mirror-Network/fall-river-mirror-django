"""Fall River Mirror editorial MCP server (comics tools)."""

from __future__ import annotations

import logging
from typing import Any

from django.conf import settings
from django.db import close_old_connections
from mcp import MCPError
from mcp.server import MCPServer
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.server.mcpserver.context import Context
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolRequestParams, ListToolsResult

from api.client_auth import AuthPrincipal, write_audit
from api.comics import (
    ComicPublishError,
    approve_run,
    create_run,
    list_runs,
    list_series as comics_list_series,
    publish_run,
    public_base_url,
    reject_run,
    run_to_api_dict,
)
from api.mcp_auth import MCP_PRINCIPAL_SCOPE_KEY
from api.models.api_client_token import (
    SCOPE_COMICS_CREATE,
    SCOPE_COMICS_PUBLISH,
    SCOPE_COMICS_READ,
    SCOPE_COMICS_REVIEW,
)

logger = logging.getLogger(__name__)

INSTRUCTIONS = (
    "This is the Fall River Mirror editorial MCP. First tools are comics. "
    "create_comic spends OpenAI credits (gpt-image-2.6-flare panels) and stops at "
    "in_review (or draft if no_image); it never publishes. publish_run exists "
    "only for tokens with comics:publish, which Alfred should not have. "
    "Preview URLs are secret, expire (default 72 hours), and should be sent to "
    "Ronald rather than posted publicly. The dev host is tailnet-only."
)

TOOL_SCOPES: dict[str, str] = {
    "list_series": SCOPE_COMICS_READ,
    "list_review_queue": SCOPE_COMICS_READ,
    "get_comic_run": SCOPE_COMICS_READ,
    "create_comic": SCOPE_COMICS_CREATE,
    "approve_run": SCOPE_COMICS_REVIEW,
    "reject_run": SCOPE_COMICS_REVIEW,
    "publish_run": SCOPE_COMICS_PUBLISH,
}


def _default_mcp_hosts() -> list[str]:
    return [
        "django-mirror-dev.ferret-boa.ts.net",
        "django-mirror.ferret-boa.ts.net",
        "localhost",
        "127.0.0.1",
    ]


def mcp_allowed_hosts() -> list[str]:
    raw = (getattr(settings, "MCP_ALLOWED_HOSTS", None) or "").strip()
    hosts = [h.strip() for h in raw.split(",") if h.strip()] if raw else _default_mcp_hosts()
    # Never treat bare * as valid.
    hosts = [h for h in hosts if h != "*"]
    expanded: list[str] = []
    seen: set[str] = set()
    for host in hosts:
        bare = host.split(":")[0] if "://" not in host else host
        for candidate in (bare, f"{bare}:*"):
            if candidate not in seen:
                expanded.append(candidate)
                seen.add(candidate)
    return expanded


def mcp_allowed_origins() -> list[str]:
    raw = (getattr(settings, "MCP_ALLOWED_ORIGINS", None) or "").strip()
    if not raw:
        return []
    return [o.strip() for o in raw.split(",") if o.strip()]


def transport_security_settings() -> TransportSecuritySettings:
    return TransportSecuritySettings(
        allowed_hosts=mcp_allowed_hosts(),
        allowed_origins=mcp_allowed_origins(),
    )


def _principal_from_request(request) -> AuthPrincipal | None:
    if request is None:
        return None
    scope = getattr(request, "scope", None) or {}
    principal = scope.get(MCP_PRINCIPAL_SCOPE_KEY)
    if isinstance(principal, AuthPrincipal):
        return principal
    state = getattr(request, "state", None)
    if state is not None:
        principal = getattr(state, MCP_PRINCIPAL_SCOPE_KEY, None)
        if isinstance(principal, AuthPrincipal):
            return principal
        if isinstance(state, dict):
            principal = state.get(MCP_PRINCIPAL_SCOPE_KEY)
            if isinstance(principal, AuthPrincipal):
                return principal
    return None


def _principal_from_ctx(ctx: ServerRequestContext | Context) -> AuthPrincipal | None:
    if isinstance(ctx, Context):
        try:
            request = ctx.request_context.request
        except ValueError:
            return None
        return _principal_from_request(request)
    return _principal_from_request(getattr(ctx, "request", None))


def _request_from_ctx(ctx: Context):
    try:
        return ctx.request_context.request
    except ValueError:
        return None


def _base_url_for_request(request) -> str | None:
    configured = public_base_url()
    if configured:
        return configured
    if request is None:
        return None
    # Best-effort public origin for tests / local ASGI.
    headers = getattr(request, "headers", None)
    host = None
    if headers is not None:
        host = headers.get("host") or headers.get("x-forwarded-host")
    if not host:
        return None
    proto = "http"
    if headers is not None:
        forwarded = (headers.get("x-forwarded-proto") or "").split(",")[0].strip()
        if forwarded:
            proto = forwarded
        elif getattr(request, "url", None) is not None:
            proto = request.url.scheme or proto
    return f"{proto}://{host}".rstrip("/")


def _require_tool_scope(ctx: Context, scope: str) -> AuthPrincipal:
    principal = _principal_from_ctx(ctx)
    if principal is None:
        raise MCPError(code=401, message="Unauthorized")
    if scope not in principal.scopes:
        raise MCPError(code=403, message=f"Missing scope: {scope}")
    return principal


def _map_publish_error(exc: ComicPublishError) -> str:
    return f"HTTP {exc.status}: {exc}"


def _audit_tool(
    ctx: Context,
    *,
    principal: AuthPrincipal | None,
    action: str,
    object_id=None,
    success: bool,
    status: int,
    error: str = "",
) -> None:
    write_audit(
        principal=principal,
        action=action,
        object_type="comic_run" if object_id is not None else "",
        object_id=object_id,
        success=success,
        status=status,
        error=error,
        request=_request_from_ctx(ctx),
    )


def _tools_from_list_result(result: Any) -> list[Any] | None:
    """``call_next`` may return a typed ListToolsResult or a plain dict."""
    if isinstance(result, ListToolsResult):
        return list(result.tools)
    if isinstance(result, dict) and "tools" in result:
        return list(result.get("tools") or [])
    return None


def _tool_name(tool: Any) -> str:
    if isinstance(tool, dict):
        return str(tool.get("name") or "")
    return str(getattr(tool, "name", "") or "")


async def _filter_tools_middleware(
    ctx: ServerRequestContext, call_next: CallNext
) -> HandlerResult:
    result = await call_next(ctx)
    if ctx.method == "tools/list":
        tools = _tools_from_list_result(result)
        if tools is not None:
            principal = _principal_from_ctx(ctx)
            scopes = principal.scopes if principal is not None else frozenset()
            filtered = [
                tool for tool in tools if TOOL_SCOPES.get(_tool_name(tool)) in scopes
            ]
            if isinstance(result, dict):
                out = dict(result)
                out["tools"] = filtered
                return out
            return ListToolsResult(tools=filtered)
    if ctx.method == "tools/call":
        params = ctx.params if isinstance(ctx.params, dict) else None
        name = None
        if isinstance(ctx.params, CallToolRequestParams):
            name = ctx.params.name
        elif params:
            name = params.get("name")
        required = TOOL_SCOPES.get(name or "")
        if required:
            principal = _principal_from_ctx(ctx)
            if principal is None or required not in principal.scopes:
                raise MCPError(
                    code=403,
                    message=f"Missing scope: {required}",
                )
    return result


mcp = MCPServer(
    "Fall River Mirror",
    instructions=INSTRUCTIONS,
    middleware=[_filter_tools_middleware],
)


@mcp.tool(
    name="list_series",
    description=(
        "List comic series on this site (slug, name, whether the series is active, "
        "panel count, creator and artist bylines)."
    ),
)
def list_series_tool(ctx: Context) -> list[dict]:
    close_old_connections()
    try:
        _require_tool_scope(ctx, SCOPE_COMICS_READ)
        return comics_list_series()
    finally:
        close_old_connections()


@mcp.tool(
    name="list_review_queue",
    description=(
        "List comic runs in the review queue. Defaults to status in_review, newest first. "
        "Each panel includes a secret absolute preview image URL that remains valid until "
        "it expires (default 72 hours). Fetching this list does not rotate those URLs."
    ),
)
def list_review_queue(
    ctx: Context,
    status: str = "in_review",
    limit: int = 10,
) -> list[dict]:
    close_old_connections()
    try:
        _require_tool_scope(ctx, SCOPE_COMICS_READ)
        base = _base_url_for_request(_request_from_ctx(ctx))
        return list_runs(status=status, limit=limit, base_url=base)
    finally:
        close_old_connections()


@mcp.tool(
    name="get_comic_run",
    description=(
        "Get one comic run by id, including script, panel text, and absolute preview "
        "image URLs. The URLs are secret and stay valid until expiry; this call does "
        "not invalidate earlier links."
    ),
)
def get_comic_run(ctx: Context, run_id: int) -> dict:
    close_old_connections()
    try:
        _require_tool_scope(ctx, SCOPE_COMICS_READ)
        from api.comics import _get_run

        base = _base_url_for_request(_request_from_ctx(ctx))
        try:
            return run_to_api_dict(_get_run(run_id), base_url=base)
        except ComicPublishError as exc:
            raise MCPError(code=exc.status, message=_map_publish_error(exc)) from exc
    finally:
        close_old_connections()


@mcp.tool(
    name="create_comic",
    description=(
        "Create a new comic strip for a series (default rats-and-chickens) from recent "
        "city anchors, or from one news article if from_id or from_slug is set. Drawing "
        "panels calls OpenAI (gpt-image-2.6-flare) and spends credits; set no_image=true for a "
        "faster text-only draft. The run is left in_review (or draft if no_image) and "
        "is not published. Confirm with Ronald before creating a drawn strip."
    ),
)
def create_comic(
    ctx: Context,
    series: str = "rats-and-chickens",
    from_id: int | None = None,
    from_slug: str | None = None,
    no_image: bool = False,
) -> dict:
    close_old_connections()
    principal = None
    try:
        principal = _require_tool_scope(ctx, SCOPE_COMICS_CREATE)
        base = _base_url_for_request(_request_from_ctx(ctx))
        try:
            run = create_run(
                series,
                from_id=from_id,
                from_slug=from_slug,
                draw=not no_image,
            )
            result = run_to_api_dict(run, base_url=base)
            _audit_tool(
                ctx,
                principal=principal,
                action="create_comic",
                object_id=run.pk,
                success=True,
                status=200,
            )
            return result
        except ComicPublishError as exc:
            _audit_tool(
                ctx,
                principal=principal,
                action="create_comic",
                success=False,
                status=exc.status,
                error=str(exc),
            )
            raise MCPError(code=exc.status, message=_map_publish_error(exc)) from exc
    finally:
        close_old_connections()


@mcp.tool(
    name="approve_run",
    description=(
        "Approve a comic run that is in_review. This does not publish it. "
        "Publishing is a separate permission."
    ),
)
def approve_run_tool(ctx: Context, run_id: int) -> dict:
    close_old_connections()
    principal = None
    try:
        principal = _require_tool_scope(ctx, SCOPE_COMICS_REVIEW)
        base = _base_url_for_request(_request_from_ctx(ctx))
        try:
            run = approve_run(run_id, actor=principal.actor_label)
            result = run_to_api_dict(run, base_url=base)
            _audit_tool(
                ctx,
                principal=principal,
                action="approve_run",
                object_id=run_id,
                success=True,
                status=200,
            )
            return result
        except ComicPublishError as exc:
            _audit_tool(
                ctx,
                principal=principal,
                action="approve_run",
                object_id=run_id,
                success=False,
                status=exc.status,
                error=str(exc),
            )
            raise MCPError(code=exc.status, message=_map_publish_error(exc)) from exc
    finally:
        close_old_connections()


@mcp.tool(
    name="reject_run",
    description=(
        "Reject a comic run that is in_review or approved, with a required feedback "
        "note for the creator. The run is not published."
    ),
)
def reject_run_tool(ctx: Context, run_id: int, reason: str) -> dict:
    close_old_connections()
    principal = None
    try:
        principal = _require_tool_scope(ctx, SCOPE_COMICS_REVIEW)
        cleaned = (reason or "").strip()
        if not cleaned:
            raise MCPError(code=400, message="reason is required and must be non-empty")
        base = _base_url_for_request(_request_from_ctx(ctx))
        try:
            run = reject_run(run_id, reason=cleaned, actor=principal.actor_label)
            result = run_to_api_dict(run, base_url=base)
            _audit_tool(
                ctx,
                principal=principal,
                action="reject_run",
                object_id=run_id,
                success=True,
                status=200,
            )
            return result
        except ComicPublishError as exc:
            _audit_tool(
                ctx,
                principal=principal,
                action="reject_run",
                object_id=run_id,
                success=False,
                status=exc.status,
                error=str(exc),
            )
            raise MCPError(code=exc.status, message=_map_publish_error(exc)) from exc
    finally:
        close_old_connections()


@mcp.tool(
    name="publish_run",
    description=(
        "Publish an approved comic run as a public article. Requires the comics:publish "
        "scope, which is off by default. After publish, the public pages may need a "
        "static site rebuild before the strip appears on Entertainment or the archive."
    ),
)
def publish_run_tool(ctx: Context, run_id: int) -> dict:
    close_old_connections()
    principal = None
    try:
        principal = _require_tool_scope(ctx, SCOPE_COMICS_PUBLISH)
        try:
            result = publish_run(run_id)
            _audit_tool(
                ctx,
                principal=principal,
                action="publish_run",
                object_id=run_id,
                success=True,
                status=200,
            )
            return result
        except ComicPublishError as exc:
            _audit_tool(
                ctx,
                principal=principal,
                action="publish_run",
                object_id=run_id,
                success=False,
                status=exc.status,
                error=str(exc),
            )
            raise MCPError(code=exc.status, message=_map_publish_error(exc)) from exc
    finally:
        close_old_connections()


def build_mcp_asgi_app():
    """Return the Streamable HTTP Starlette app (call once at ASGI import time)."""
    return mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=transport_security_settings(),
    )
