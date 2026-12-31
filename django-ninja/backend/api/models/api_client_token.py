"""Per-client scoped API tokens and write audit log."""

from __future__ import annotations

import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


SCOPE_COMICS_READ = "comics:read"
SCOPE_COMICS_CREATE = "comics:create"
SCOPE_COMICS_REVIEW = "comics:review"
SCOPE_COMICS_PUBLISH = "comics:publish"
SCOPE_STORYLINES_READ = "storylines:read"
SCOPE_STORYLINES_MANAGE = "storylines:manage"

SCOPE_CATALOG: tuple[tuple[str, str], ...] = (
    (SCOPE_COMICS_READ, "Comics read (list/get series and runs)"),
    (SCOPE_COMICS_CREATE, "Comics create (OpenAI spend)"),
    (SCOPE_COMICS_REVIEW, "Comics review (approve/reject/revise/draw)"),
    (SCOPE_COMICS_PUBLISH, "Comics publish (public article)"),
    (SCOPE_STORYLINES_READ, "Storylines read (list/get storylines and timelines)"),
    (SCOPE_STORYLINES_MANAGE, "Storylines manage (manual override writes)"),
)

KNOWN_SCOPES = frozenset(scope for scope, _label in SCOPE_CATALOG)
DEFAULT_TOKEN_SCOPES = [SCOPE_COMICS_READ, SCOPE_COMICS_CREATE, SCOPE_COMICS_REVIEW]
ALL_COMICS_SCOPES = frozenset(
    {
        SCOPE_COMICS_READ,
        SCOPE_COMICS_CREATE,
        SCOPE_COMICS_REVIEW,
        SCOPE_COMICS_PUBLISH,
    }
)
ALL_STORYLINES_SCOPES = frozenset(
    {SCOPE_STORYLINES_READ, SCOPE_STORYLINES_MANAGE}
)

TOKEN_PREFIX_MARKER = "frm_"
TOKEN_PREFIX_DISPLAY_LEN = 12  # includes "frm_"


def generate_token_plaintext() -> str:
    return TOKEN_PREFIX_MARKER + secrets.token_urlsafe(32)


def hash_token(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def normalize_scopes(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        scope = item.strip()
        if scope in KNOWN_SCOPES and scope not in seen:
            out.append(scope)
            seen.add(scope)
    return out


class ApiClientToken(models.Model):
    name = models.CharField(max_length=128)
    token_prefix = models.CharField(max_length=16, db_index=True)
    token_hash = models.CharField(max_length=64, unique=True)
    scopes = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="api_client_tokens",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True, default="")

    class Meta:
        db_table = "api_client_tokens"
        ordering = ["-created_at"]
        verbose_name = "API client token"
        verbose_name_plural = "API client tokens"

    def __str__(self) -> str:
        return f"{self.name} ({self.token_prefix}…)"

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return self.expires_at <= timezone.now()

    @property
    def is_active(self) -> bool:
        return not self.is_revoked and not self.is_expired

    def scope_set(self) -> frozenset[str]:
        return frozenset(normalize_scopes(self.scopes))

    def has_scopes(self, *required: str) -> bool:
        have = self.scope_set()
        return all(scope in have for scope in required)

    def assign_plaintext(self, plaintext: str) -> None:
        raw = (plaintext or "").strip()
        if not raw:
            raise ValueError("Token plaintext is required")
        self.token_prefix = raw[:TOKEN_PREFIX_DISPLAY_LEN]
        self.token_hash = hash_token(raw)

    def revoke(self) -> None:
        if self.revoked_at is None:
            self.revoked_at = timezone.now()
            self.save(update_fields=["revoked_at"])


class ApiClientTokenAudit(models.Model):
    token = models.ForeignKey(
        ApiClientToken,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_rows",
    )
    token_prefix = models.CharField(max_length=16, blank=True, default="")
    token_name = models.CharField(max_length=128, blank=True, default="")
    actor = models.CharField(max_length=128, blank=True, default="")
    action = models.CharField(max_length=255)
    object_type = models.CharField(max_length=64, blank=True, default="")
    object_id = models.CharField(max_length=64, blank=True, default="")
    success = models.BooleanField(default=True)
    status = models.PositiveSmallIntegerField(default=200)
    error = models.TextField(blank=True, default="")
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "api_client_token_audit"
        ordering = ["-created_at"]
        verbose_name = "API client token audit"
        verbose_name_plural = "API client token audits"

    def __str__(self) -> str:
        return f"{self.action} ({self.status}) @ {self.created_at}"
