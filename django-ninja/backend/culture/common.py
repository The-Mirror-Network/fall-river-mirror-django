"""Shared helpers for Culture models (slug, photos, published flag)."""

from __future__ import annotations

from django.utils import timezone
from django.utils.text import slugify

# JPEG / PNG / WebP magic bytes — no Pillow required.
_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_WEBP_RIFF = b"RIFF"
_WEBP_WEBP = b"WEBP"

PHOTO_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_PHOTO_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})


def unique_slug_for(model_cls, name: str, *, exclude_pk: int | None = None) -> str:
    """Build a unique slug from a display name."""
    base = slugify(name)[:160] or "person"
    candidate = base
    n = 2
    while True:
        qs = model_cls.objects.filter(slug=candidate)
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if not qs.exists():
            return candidate
        suffix = f"-{n}"
        candidate = f"{base[: 180 - len(suffix)]}{suffix}"
        n += 1


def detect_image_content_type(data: bytes) -> str | None:
    """Return image/jpeg, image/png, or image/webp from leading bytes, else None."""
    if not data:
        return None
    if data.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    if data.startswith(_PNG_MAGIC):
        return "image/png"
    if (
        len(data) >= 12
        and data[:4] == _WEBP_RIFF
        and data[8:12] == _WEBP_WEBP
    ):
        return "image/webp"
    return None


def stamp_published_at(instance, *, was_published: bool) -> None:
    """Set published_at the first time is_published becomes True."""
    if instance.is_published and not was_published and instance.published_at is None:
        instance.published_at = timezone.now()
