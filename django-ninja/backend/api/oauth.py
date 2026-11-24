"""GitHub, Google, Apple, and Facebook authorization-code login."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.signing import BadSignature, TimestampSigner
from django.utils import timezone

from api.chat_gate import get_or_create_reader, username_for_email
from api.models.social_identity import SocialIdentity

PROVIDERS = ("github", "google", "apple", "facebook")
STATE_SALT = "frm-oauth-state"
STATE_MAX_AGE = 600
HTTP_TIMEOUT = 20
FACEBOOK_GRAPH = "v21.0"

_AUTHORIZE = {
    "github": "https://github.com/login/oauth/authorize",
    "google": "https://accounts.google.com/o/oauth2/v2/auth",
    "apple": "https://appleid.apple.com/auth/authorize",
    "facebook": f"https://www.facebook.com/{FACEBOOK_GRAPH}/dialog/oauth",
}
_SCOPES = {
    "github": "read:user user:email",
    "google": "openid email profile",
    "apple": "name email",
    "facebook": "email,public_profile",
}


class OAuthError(Exception):
    pass


@dataclass(frozen=True)
class OAuthProfile:
    provider: str
    subject: str
    email: str
    display_name: str


def public_origin() -> str:
    return str(settings.OAUTH_PUBLIC_URL).rstrip("/")


def callback_url(provider: str) -> str:
    return f"{public_origin()}/api/auth/{provider}/callback"


def configured_providers() -> dict[str, bool]:
    return {
        "github": bool(
            settings.OAUTH_GITHUB_CLIENT_ID and settings.OAUTH_GITHUB_CLIENT_SECRET
        ),
        "google": bool(
            settings.OAUTH_GOOGLE_CLIENT_ID and settings.OAUTH_GOOGLE_CLIENT_SECRET
        ),
        "apple": bool(
            settings.OAUTH_APPLE_CLIENT_ID
            and settings.OAUTH_APPLE_TEAM_ID
            and settings.OAUTH_APPLE_KEY_ID
            and settings.OAUTH_APPLE_PRIVATE_KEY
        ),
        "facebook": bool(
            settings.OAUTH_FACEBOOK_CLIENT_ID
            and settings.OAUTH_FACEBOOK_CLIENT_SECRET
        ),
    }


def safe_next(raw: str | None) -> str:
    path = (raw or "/").strip()
    if not path.startswith("/") or path.startswith("//"):
        return "/"
    return path


def dump_state(provider: str, next_path: str) -> str:
    return TimestampSigner(salt=STATE_SALT).sign_object(
        {"p": provider, "n": safe_next(next_path)}
    )


def load_state(token: str, provider: str) -> dict[str, str]:
    data = TimestampSigner(salt=STATE_SALT).unsign_object(
        token, max_age=STATE_MAX_AGE
    )
    if not isinstance(data, dict) or data.get("p") != provider:
        raise BadSignature("oauth provider mismatch")
    data["n"] = safe_next(str(data.get("n") or "/"))
    return data


def authorization_url(provider: str, state: str) -> str:
    if provider not in _AUTHORIZE:
        raise OAuthError("Unknown provider")
    params: dict[str, str] = {
        "client_id": _client_id(provider),
        "redirect_uri": callback_url(provider),
        "state": state,
        "scope": _SCOPES[provider],
        "response_type": "code",
    }
    if provider == "google":
        params["prompt"] = "select_account"
    if provider == "apple":
        params["response_mode"] = "form_post"
    return f"{_AUTHORIZE[provider]}?{urlencode(params)}"


def exchange_code(
    provider: str, code: str, user_payload: str = ""
) -> OAuthProfile:
    if provider == "github":
        return _github_profile(code)
    if provider == "google":
        return _google_profile(code)
    if provider == "apple":
        return _apple_profile(code, user_payload)
    if provider == "facebook":
        return _facebook_profile(code)
    raise OAuthError("Unknown provider")


def login_from_profile(profile: OAuthProfile):
    identity = (
        SocialIdentity.objects.filter(
            provider=profile.provider, subject=profile.subject
        )
        .select_related("user")
        .first()
    )
    if identity is not None:
        _refresh_identity(identity, profile)
        return identity.user

    if profile.email:
        user, _created = get_or_create_reader(profile.email)
    else:
        user = _username_only_reader(f"{profile.provider}-{profile.subject}")
    _apply_display_name(user, profile.display_name)
    SocialIdentity.objects.create(
        user=user,
        provider=profile.provider,
        subject=profile.subject,
        email=profile.email,
        display_name=profile.display_name,
    )
    return user


def _client_id(provider: str) -> str:
    return {
        "github": settings.OAUTH_GITHUB_CLIENT_ID,
        "google": settings.OAUTH_GOOGLE_CLIENT_ID,
        "apple": settings.OAUTH_APPLE_CLIENT_ID,
        "facebook": settings.OAUTH_FACEBOOK_CLIENT_ID,
    }[provider]


def _client_secret(provider: str) -> str:
    if provider == "apple":
        return apple_client_secret()
    return {
        "github": settings.OAUTH_GITHUB_CLIENT_SECRET,
        "google": settings.OAUTH_GOOGLE_CLIENT_SECRET,
        "facebook": settings.OAUTH_FACEBOOK_CLIENT_SECRET,
    }[provider]


def apple_client_secret() -> str:
    import jwt

    now = int(timezone.now().timestamp())
    return jwt.encode(
        {
            "iss": settings.OAUTH_APPLE_TEAM_ID,
            "iat": now,
            "exp": now + 86400,
            "aud": "https://appleid.apple.com",
            "sub": settings.OAUTH_APPLE_CLIENT_ID,
        },
        settings.OAUTH_APPLE_PRIVATE_KEY,
        algorithm="ES256",
        headers={"kid": settings.OAUTH_APPLE_KEY_ID},
    )


def _github_profile(code: str) -> OAuthProfile:
    token = request_json(
        "POST",
        "https://github.com/login/oauth/access_token",
        form={
            "client_id": settings.OAUTH_GITHUB_CLIENT_ID,
            "client_secret": settings.OAUTH_GITHUB_CLIENT_SECRET,
            "code": code,
            "redirect_uri": callback_url("github"),
        },
    )
    access = token.get("access_token")
    if not access:
        raise OAuthError(token.get("error_description") or "GitHub token failed")
    user = request_json(
        "GET",
        "https://api.github.com/user",
        headers={"Authorization": f"Bearer {access}"},
    )
    email = (user.get("email") or "").strip().lower()
    if not email:
        emails = request_json(
            "GET",
            "https://api.github.com/user/emails",
            headers={"Authorization": f"Bearer {access}"},
        )
        email = _primary_github_email(emails)
    subject = str(user.get("id") or "")
    if not subject:
        raise OAuthError("GitHub profile missing id")
    return OAuthProfile(
        provider="github",
        subject=subject,
        email=email,
        display_name=(user.get("name") or user.get("login") or "").strip(),
    )


def _google_profile(code: str) -> OAuthProfile:
    token = request_json(
        "POST",
        "https://oauth2.googleapis.com/token",
        form={
            "client_id": settings.OAUTH_GOOGLE_CLIENT_ID,
            "client_secret": settings.OAUTH_GOOGLE_CLIENT_SECRET,
            "code": code,
            "redirect_uri": callback_url("google"),
            "grant_type": "authorization_code",
        },
    )
    access = token.get("access_token")
    if not access:
        raise OAuthError(token.get("error_description") or "Google token failed")
    user = request_json(
        "GET",
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {access}"},
    )
    subject = str(user.get("sub") or "")
    if not subject:
        raise OAuthError("Google profile missing sub")
    return OAuthProfile(
        provider="google",
        subject=subject,
        email=(user.get("email") or "").strip().lower(),
        display_name=(user.get("name") or "").strip(),
    )


def _facebook_profile(code: str) -> OAuthProfile:
    token = request_json(
        "GET",
        "https://graph.facebook.com/"
        f"{FACEBOOK_GRAPH}/oauth/access_token?{urlencode({
            'client_id': settings.OAUTH_FACEBOOK_CLIENT_ID,
            'client_secret': settings.OAUTH_FACEBOOK_CLIENT_SECRET,
            'redirect_uri': callback_url('facebook'),
            'code': code,
        })}",
    )
    access = token.get("access_token")
    if not access:
        raise OAuthError(token.get("error_description") or "Facebook token failed")
    user = request_json(
        "GET",
        "https://graph.facebook.com/"
        f"{FACEBOOK_GRAPH}/me?{urlencode({
            'fields': 'id,name,email',
            'access_token': access,
        })}",
    )
    subject = str(user.get("id") or "")
    if not subject:
        raise OAuthError("Facebook profile missing id")
    return OAuthProfile(
        provider="facebook",
        subject=subject,
        email=(user.get("email") or "").strip().lower(),
        display_name=(user.get("name") or "").strip(),
    )


def _apple_profile(code: str, user_payload: str) -> OAuthProfile:
    import jwt
    from jwt import PyJWKClient

    token = request_json(
        "POST",
        "https://appleid.apple.com/auth/token",
        form={
            "client_id": settings.OAUTH_APPLE_CLIENT_ID,
            "client_secret": apple_client_secret(),
            "code": code,
            "redirect_uri": callback_url("apple"),
            "grant_type": "authorization_code",
        },
    )
    id_token = token.get("id_token")
    if not id_token:
        raise OAuthError(token.get("error_description") or "Apple token failed")
    signing_key = PyJWKClient(
        "https://appleid.apple.com/auth/keys"
    ).get_signing_key_from_jwt(id_token)
    claims = jwt.decode(
        id_token,
        signing_key.key,
        algorithms=["RS256"],
        audience=settings.OAUTH_APPLE_CLIENT_ID,
        issuer="https://appleid.apple.com",
    )
    email = (claims.get("email") or "").strip().lower()
    display_name = _apple_display_name(user_payload)
    if not email:
        try:
            extra = json.loads(user_payload or "")
            email = (extra.get("email") or "").strip().lower()
        except json.JSONDecodeError:
            email = ""
    subject = str(claims.get("sub") or "")
    if not subject:
        raise OAuthError("Apple profile missing sub")
    return OAuthProfile(
        provider="apple",
        subject=subject,
        email=email,
        display_name=display_name,
    )


def _apple_display_name(user_payload: str) -> str:
    if not user_payload:
        return ""
    try:
        extra = json.loads(user_payload)
    except json.JSONDecodeError:
        return ""
    name = extra.get("name") or {}
    return " ".join(
        part for part in (name.get("firstName"), name.get("lastName")) if part
    ).strip()


def _primary_github_email(emails: Any) -> str:
    if not isinstance(emails, list):
        return ""
    primary = ""
    for row in emails:
        if not isinstance(row, dict) or not row.get("email"):
            continue
        address = str(row["email"]).strip().lower()
        if row.get("primary") and row.get("verified", True):
            return address
        if not primary:
            primary = address
    return primary


def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    form: dict[str, str] | None = None,
) -> Any:
    hdrs = {
        "Accept": "application/json",
        "User-Agent": "FallRiverMirror/1.0",
    }
    if headers:
        hdrs.update(headers)
    data = None
    if form is not None:
        data = urlencode(form).encode()
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    request = Request(url, data=data, headers=hdrs, method=method)
    try:
        with urlopen(request, timeout=HTTP_TIMEOUT) as response:
            raw = response.read().decode()
    except HTTPError as exc:
        detail = exc.read().decode()[:300] if exc.fp else str(exc)
        raise OAuthError(detail or str(exc)) from exc
    except URLError as exc:
        raise OAuthError(str(exc.reason or exc)) from exc
    if not raw:
        return {}
    return json.loads(raw)


def _username_only_reader(raw: str):
    from django.contrib.auth import get_user_model

    User = get_user_model()
    username = username_for_email(raw.replace("@", "-"))
    if User.objects.filter(username=username).exists():
        username = f"{username[:140]}-{User.objects.count()}"
    user = User(username=username, email="")
    user.set_unusable_password()
    user.save()
    return user


def _apply_display_name(user, display_name: str) -> None:
    if not display_name or user.first_name:
        return
    parts = display_name.split(None, 1)
    user.first_name = parts[0][:150]
    user.last_name = (parts[1] if len(parts) > 1 else "")[:150]
    user.save(update_fields=["first_name", "last_name"])


def _refresh_identity(identity: SocialIdentity, profile: OAuthProfile) -> None:
    fields: list[str] = []
    if profile.email and identity.email != profile.email:
        identity.email = profile.email
        fields.append("email")
    if profile.display_name and identity.display_name != profile.display_name:
        identity.display_name = profile.display_name
        fields.append("display_name")
    if fields:
        identity.save(update_fields=[*fields, "updated_at"])
    if profile.email and not identity.user.email:
        identity.user.email = profile.email
        identity.user.save(update_fields=["email"])
    _apply_display_name(identity.user, profile.display_name)
