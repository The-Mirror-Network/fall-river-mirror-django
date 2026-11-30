from django.contrib.auth import login, logout
from django.core.signing import BadSignature, SignatureExpired
from django.http import HttpResponseRedirect, JsonResponse
from ninja import Query, Router, Schema

from api.chat_gate import clear_chat_gate_cookie, set_chat_gate_cookie, touch_reader
from api.oauth import (
    OAuthError,
    OAuthProfile,
    PROVIDERS,
    authorization_url,
    configured_providers,
    dump_state,
    exchange_code,
    load_state,
    login_from_profile,
    safe_next,
)

router = Router(tags=["auth"])


class ProvidersOut(Schema):
    github: bool
    google: bool
    apple: bool
    facebook: bool


class MeOut(Schema):
    authenticated: bool
    email: str = ""
    display_name: str = ""
    provider: str = ""


@router.get("/providers", response=ProvidersOut)
def providers(request):
    flags = configured_providers()
    return ProvidersOut(
        github=flags["github"],
        google=flags["google"],
        apple=flags["apple"],
        facebook=flags["facebook"],
    )


@router.get("/me", response=MeOut)
def me(request):
    """
    Current user identity.
    
    Supports both social login (api/oauth.py) and allauth email login.
    Response shape must stay stable for the frontend AuthCta.
    """
    user = request.user
    if not user.is_authenticated:
        response = MeOut(authenticated=False)
        # Set Cache-Control for authenticated check
        from django.http import JsonResponse
        json_response = JsonResponse(response.dict())
        json_response["Cache-Control"] = "private, no-store"
        return json_response
    
    identity = user.social_identities.order_by("id").first()
    display = user.get_full_name().strip() or user.email or user.username
    
    # Provider: OAuth provider (github, google, etc.) or "email" for allauth
    provider = identity.provider if identity else ""
    if not provider and user.email:
        # Allauth email login (no social identity)
        provider = "email"
    
    response = MeOut(
        authenticated=True,
        email=user.email or "",
        display_name=display,
        provider=provider,
    )
    from django.http import JsonResponse
    json_response = JsonResponse(response.dict())
    json_response["Cache-Control"] = "private, no-store"
    return json_response


@router.post("/logout")
def logout_view(request):
    logout(request)
    response = JsonResponse({"ok": True})
    clear_chat_gate_cookie(response)
    return response


@router.get("/{provider}/start")
def start(request, provider: str, next: str = Query("/", alias="next")):
    if provider not in PROVIDERS:
        return HttpResponseRedirect("/signin/?error=oauth")
    if not configured_providers().get(provider):
        return HttpResponseRedirect("/signin/?error=oauth")
    url = authorization_url(provider, dump_state(provider, next))
    return HttpResponseRedirect(url)


@router.get("/{provider}/callback")
def callback_get(
    request,
    provider: str,
    code: str = "",
    state: str = "",
    error: str = "",
):
    return _finish_oauth(request, provider, code, state, error, "")


@router.post("/{provider}/callback")
def callback_post(request, provider: str):
    return _finish_oauth(
        request,
        provider,
        request.POST.get("code") or "",
        request.POST.get("state") or "",
        request.POST.get("error") or "",
        request.POST.get("user") or "",
    )


def _finish_oauth(
    request,
    provider: str,
    code: str,
    state: str,
    error: str,
    user_payload: str,
):
    if provider not in PROVIDERS:
        return HttpResponseRedirect("/signin/?error=oauth")
    if error:
        return HttpResponseRedirect("/signin/?error=denied")
    try:
        payload = load_state(state, provider)
        profile: OAuthProfile = exchange_code(provider, code, user_payload)
        user = login_from_profile(profile)
    except (BadSignature, SignatureExpired, OAuthError, ValueError, KeyError):
        return HttpResponseRedirect("/signin/?error=oauth")
    login(request, user, backend="api.auth_backends.EmailOrUsernameBackend")
    touch_reader(user)
    response = HttpResponseRedirect(safe_next(payload.get("n")))
    if user.email:
        set_chat_gate_cookie(response, user.email)
    return response
