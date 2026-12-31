"""Shared auth for comics HTTP routes and the MCP Bearer mount."""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from typing import Any, Optional

from django.conf import settings
from django.http import HttpRequest
from django.utils import timezone
from ninja.errors import HttpError

from api.models.api_client_token import (
    ALL_COMICS_SCOPES,
    ApiClientToken,
    ApiClientTokenAudit,
    hash_token,
    normalize_scopes,
)

logger = logging.getLogger(__name__)

TOKEN_PREFIX_LOOKUP_LEN = 12


@dataclass(frozen=True)
class AuthPrincipal:
    kind: str  # "token" | "service-key" | "staff"
    scopes: frozenset[str]
    token: ApiClientToken | None = None
    user: Any | None = None

    @property
    def actor_label(self) -> str:
        if self.kind == "token" and self.token is not None:
            return f"token:{self.token.name}"
        if self.kind == "service-key":
            return "service-key"
        if self.user is not None:
            return getattr(self.user, "username", None) or str(
                getattr(self.user, "pk", "staff")
            )
        return self.kind

    def has_scopes(self, *required: str) -> bool:
        return all(scope in self.scopes for scope in required)


def _comics_service_key() -> str:
    return (getattr(settings, "COMICS_SERVICE_KEY", None) or "").strip()


def lookup_api_token(plaintext: str) -> ApiClientToken | None:
    raw = (plaintext or "").strip()
    if not raw or len(raw) < TOKEN_PREFIX_LOOKUP_LEN:
        return None
    prefix = raw[:TOKEN_PREFIX_LOOKUP_LEN]
    digest = hash_token(raw)
    candidates = ApiClientToken.objects.filter(token_prefix=prefix)
    for row in candidates.iterator():
        if secrets.compare_digest(row.token_hash, digest):
            return row
    return None


def principal_from_token(token: ApiClientToken) -> AuthPrincipal | None:
    if not token.is_active:
        return None
    return AuthPrincipal(
        kind="token",
        scopes=token.scope_set(),
        token=token,
    )


def principal_from_service_key() -> AuthPrincipal:
    # Decision 1: full-power fallback including publish for one transition.
    return AuthPrincipal(kind="service-key", scopes=frozenset(ALL_COMICS_SCOPES))


def principal_from_staff(user) -> AuthPrincipal:
    return AuthPrincipal(
        kind="staff",
        scopes=frozenset(ALL_COMICS_SCOPES),
        user=user,
    )


def touch_last_used(token: ApiClientToken) -> None:
    try:
        ApiClientToken.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
    except Exception:  # noqa: BLE001
        logger.exception("Failed to update last_used_at for token %s", token.pk)


def resolve_http_principal(
    request: HttpRequest,
    *,
    allow_staff: bool = True,
) -> AuthPrincipal | None:
    """Resolve auth for Django/Ninja requests.

    Order:
    1. Authorization: Bearer <token> — ApiClientToken, or COMICS_SERVICE_KEY (transition).
       Invalid/revoked/expired Bearer fails closed (no fallthrough).
    2. X-Comics-Service-Key matching COMICS_SERVICE_KEY.
    3. Authenticated staff session (HTTP only when allow_staff=True).
    """
    auth_header = request.headers.get("Authorization") or request.META.get(
        "HTTP_AUTHORIZATION", ""
    )
    if auth_header:
        scheme, _, value = auth_header.strip().partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            bearer = value.strip()
            expected = _comics_service_key()
            if expected and secrets.compare_digest(bearer, expected):
                return principal_from_service_key()
            token = lookup_api_token(bearer)
            if token is None:
                return None
            principal = principal_from_token(token)
            if principal is None:
                return None
            touch_last_used(token)
            return principal
        # Non-Bearer Authorization present: ignore and continue (legacy clients).

    key = request.headers.get("X-Comics-Service-Key")
    expected = _comics_service_key()
    if expected and key:
        if secrets.compare_digest(key.strip(), expected):
            return principal_from_service_key()
        # Wrong key falls through to staff (existing behavior).

    if allow_staff:
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            if getattr(user, "is_staff", False):
                return principal_from_staff(user)
            raise HttpError(403, "Staff only")
    return None


def resolve_bearer_principal(authorization_header: str | None) -> AuthPrincipal | None:
    """Resolve MCP / ASGI Bearer auth (no staff session)."""
    if not authorization_header:
        return None
    scheme, _, value = authorization_header.strip().partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    bearer = value.strip()
    expected = _comics_service_key()
    if expected and secrets.compare_digest(bearer, expected):
        return principal_from_service_key()
    token = lookup_api_token(bearer)
    if token is None:
        return None
    principal = principal_from_token(token)
    if principal is None:
        return None
    touch_last_used(token)
    return principal


def require_scopes(principal: AuthPrincipal | None, *required: str) -> AuthPrincipal:
    if principal is None:
        raise HttpError(401, "Unauthorized")
    missing = [scope for scope in required if scope not in principal.scopes]
    if missing:
        raise HttpError(403, f"Missing scope: {', '.join(missing)}")
    return principal


def client_ip(request) -> str | None:
    if request is None:
        return None
    meta = getattr(request, "META", None) or {}
    forwarded = meta.get("HTTP_X_FORWARDED_FOR") or ""
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    # Starlette Request
    client = getattr(request, "client", None)
    if client is not None and getattr(client, "host", None):
        return client.host
    return meta.get("REMOTE_ADDR") or None


def client_user_agent(request) -> str:
    if request is None:
        return ""
    headers = getattr(request, "headers", None)
    if headers is not None:
        try:
            return (headers.get("user-agent") or "")[:512]
        except Exception:  # noqa: BLE001
            pass
    meta = getattr(request, "META", None) or {}
    return (meta.get("HTTP_USER_AGENT") or "")[:512]


def write_audit(
    *,
    principal: AuthPrincipal | None,
    action: str,
    object_type: str = "",
    object_id: str | int | None = "",
    success: bool = True,
    status: int = 200,
    error: str = "",
    request=None,
) -> None:
    """Best-effort write audit (never raises to the caller)."""
    try:
        token = principal.token if principal is not None else None
        actor = ""
        token_prefix = ""
        token_name = ""
        if principal is not None:
            actor = principal.actor_label
            if token is not None:
                token_prefix = token.token_prefix
                token_name = token.name
            elif principal.kind == "service-key":
                token_name = "service-key"
            elif principal.kind == "staff":
                token_name = actor
        ApiClientTokenAudit.objects.create(
            token=token,
            token_prefix=token_prefix,
            token_name=token_name,
            actor=actor,
            action=action,
            object_type=object_type or "",
            object_id="" if object_id is None else str(object_id),
            success=success,
            status=int(status),
            error=(error or "")[:2000],
            ip=client_ip(request),
            user_agent=client_user_agent(request),
        )
    except Exception:  # noqa: BLE001
        logger.exception("Failed to write API token audit for %s", action)


def scopes_for_openapi() -> list[str]:
    return list(normalize_scopes(list(ALL_COMICS_SCOPES)))
