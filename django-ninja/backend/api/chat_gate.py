"""Email wall for FRJ1. Cookie unlocks chat; the user row holds the address."""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.core.validators import validate_email
from django.utils import timezone

CHAT_GATE_COOKIE = "frm_chat"
CHAT_GATE_MAX_AGE = int(timedelta(days=365).total_seconds())
CHAT_GATE_SALT = "frm-chat-gate"

User = get_user_model()


def normalize_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if not email:
        raise ValueError("Enter a valid email.")
    try:
        validate_email(email)
    except ValidationError as exc:
        raise ValueError("Enter a valid email.") from exc
    return email


def signed_chat_cookie(email: str) -> str:
    return TimestampSigner(salt=CHAT_GATE_SALT).sign(normalize_email(email))


def chat_gate_email(request) -> str | None:
    raw = request.COOKIES.get(CHAT_GATE_COOKIE)
    if not raw:
        return None
    try:
        return TimestampSigner(salt=CHAT_GATE_SALT).unsign(
            raw, max_age=CHAT_GATE_MAX_AGE
        )
    except (BadSignature, SignatureExpired, ValueError):
        return None


def username_for_email(email: str) -> str:
    return email if len(email) <= 150 else email[:150]


def get_or_create_reader(email: str):
    email = normalize_email(email)
    user = User.objects.filter(email__iexact=email).order_by("id").first()
    if user is not None:
        return user, False
    username = username_for_email(email)
    if User.objects.filter(username=username).exists():
        username = f"{username[:140]}-{User.objects.count()}"
    user = User(username=username, email=email)
    user.set_unusable_password()
    user.save()
    return user, True


def touch_reader(user) -> None:
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])


def set_chat_gate_cookie(response, email: str) -> None:
    response.set_cookie(
        CHAT_GATE_COOKIE,
        signed_chat_cookie(email),
        max_age=CHAT_GATE_MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=not settings.DEBUG,
        path="/",
    )


def clear_chat_gate_cookie(response) -> None:
    response.delete_cookie(CHAT_GATE_COOKIE, path="/", samesite="Lax")
