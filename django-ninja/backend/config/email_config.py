"""SMTP settings from the environment.

A host, username, and password select Django's SMTP backend. Otherwise codes
are printed by the console backend. EMAIL_BACKEND, when set, wins either way.
"""

from __future__ import annotations

from collections.abc import Mapping

CONSOLE_BACKEND = "django.core.mail.backends.console.EmailBackend"
SMTP_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
FALLBACK_FROM = "noreply@fallrivermirror.com"


def _flag(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def email_settings_from_env(env: Mapping[str, str]) -> dict:
    host = (env.get("EMAIL_HOST") or "").strip()
    user = (env.get("EMAIL_HOST_USER") or "").strip()
    password = env.get("EMAIL_HOST_PASSWORD") or ""
    explicit = (env.get("EMAIL_BACKEND") or "").strip()
    if explicit:
        backend = explicit
    elif host and user and password:
        backend = SMTP_BACKEND
    else:
        backend = CONSOLE_BACKEND

    port_raw = (env.get("EMAIL_PORT") or "").strip()
    try:
        port = int(port_raw) if port_raw else 587
    except ValueError:
        port = 587

    use_ssl = _flag(env, "EMAIL_USE_SSL", False)
    use_tls = False if use_ssl else _flag(env, "EMAIL_USE_TLS", True)
    from_email = (env.get("DEFAULT_FROM_EMAIL") or "").strip()
    if not from_email:
        from_email = user if "@" in user else FALLBACK_FROM

    return {
        "EMAIL_BACKEND": backend,
        "EMAIL_HOST": host,
        "EMAIL_PORT": port,
        "EMAIL_HOST_USER": user,
        "EMAIL_HOST_PASSWORD": password,
        "EMAIL_USE_TLS": use_tls,
        "EMAIL_USE_SSL": use_ssl,
        "DEFAULT_FROM_EMAIL": from_email,
        "SERVER_EMAIL": from_email,
    }
