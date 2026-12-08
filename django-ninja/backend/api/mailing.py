"""Weekly mailing list on the reader account.

Joining creates the same user chat already uses. The email is the username.
A public signup stays pending until the confirm link is opened. A signed-in
reader who says yes is already verified, so that answer joins immediately.
"""

from __future__ import annotations

import html
import re
import secrets
from datetime import timedelta
from email.mime.image import MIMEImage
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, send_mail
from django.utils import timezone
from django.utils.html import strip_tags

MASTHEAD_PNG = Path(__file__).with_name("mailing_masthead.png")

from api.chat_gate import get_or_create_reader, normalize_email
from api.models import Article, UserProfile


class MailingError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def profile_for(user) -> UserProfile:
    profile, _created = UserProfile.objects.get_or_create(user=user)
    return profile


def _new_token() -> str:
    return secrets.token_urlsafe(32)


def _public_url(path: str) -> str:
    base = settings.OAUTH_PUBLIC_URL.rstrip("/")
    return f"{base}{path}"


def request_signup(raw_email: str) -> str:
    """Create or reuse the reader and mail a confirm link. Returns a status word."""
    try:
        email = normalize_email(raw_email)
    except ValueError as exc:
        raise MailingError(str(exc)) from exc
    user, _created = get_or_create_reader(email)
    profile = profile_for(user)
    if profile.is_subscribed:
        return "already"
    profile.mailing_asked = True
    profile.confirm_token = _new_token()
    profile.save(update_fields=["mailing_asked", "confirm_token"])
    link = _public_url(f"/mailing-list/confirm/?token={profile.confirm_token}")
    send_mail(
        "Confirm your Fall River Mirror email",
        (
            "Open this link to join the weekly mailing list:\n\n"
            f"{link}\n\n"
            "If you did not ask for this, ignore the email."
        ),
        settings.DEFAULT_FROM_EMAIL,
        [email],
    )
    return "confirm_sent"


def confirm_token(token: str) -> str:
    token = (token or "").strip()
    if not token:
        raise MailingError("That link is missing a token.")
    profile = UserProfile.objects.filter(confirm_token=token).select_related("user").first()
    if profile is None:
        raise MailingError("That confirm link is no longer valid.", status=404)
    if not profile.unsubscribe_token:
        profile.unsubscribe_token = _new_token()
    profile.is_subscribed = True
    profile.mailing_asked = True
    profile.confirm_token = None
    profile.save(
        update_fields=["is_subscribed", "mailing_asked", "confirm_token", "unsubscribe_token"]
    )
    return "subscribed"


def unsubscribe_token(token: str) -> str:
    token = (token or "").strip()
    if not token:
        raise MailingError("That link is missing a token.")
    profile = UserProfile.objects.filter(unsubscribe_token=token).first()
    if profile is None:
        raise MailingError("That unsubscribe link is no longer valid.", status=404)
    profile.is_subscribed = False
    profile.mailing_asked = True
    profile.save(update_fields=["is_subscribed", "mailing_asked"])
    return "unsubscribed"


def status_for(user) -> dict:
    if not getattr(user, "is_authenticated", False):
        return {"ask": False, "subscribed": False}
    profile = profile_for(user)
    return {
        "ask": not profile.mailing_asked and not profile.is_subscribed,
        "subscribed": profile.is_subscribed,
    }


def answer_prompt(user, *, yes: bool) -> str:
    if not getattr(user, "is_authenticated", False):
        raise MailingError("Sign in to answer.", status=401)
    if not (user.email or "").strip():
        raise MailingError("This account has no email.", status=400)
    profile = profile_for(user)
    profile.mailing_asked = True
    if yes:
        profile.is_subscribed = True
        profile.confirm_token = None
        if not profile.unsubscribe_token:
            profile.unsubscribe_token = _new_token()
        profile.save(
            update_fields=[
                "mailing_asked",
                "is_subscribed",
                "confirm_token",
                "unsubscribe_token",
            ]
        )
        return "subscribed"
    profile.is_subscribed = False
    profile.save(update_fields=["mailing_asked", "is_subscribed"])
    return "declined"


def story_sentence(article) -> str:
    """The first bullet, as one plain sentence."""
    raw = article.bullet_points or ""
    match = re.search(r"<li>(.*?)</li>", raw, flags=re.IGNORECASE | re.DOTALL)
    chunk = match.group(1) if match else (article.content or "")
    text = html.unescape(strip_tags(chunk))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 220:
        text = text[:219].rstrip() + "…"
    return text


def _week_label(moment) -> str:
    local = timezone.localtime(moment)
    return f"week of {local:%B} {local.day}"


def render_issue(articles, unsubscribe_url: str, *, now=None) -> tuple[str, str, str]:
    """Subject, plain text, and HTML for one weekly note."""
    moment = now or timezone.now()
    label = _week_label(moment)
    subject = f"Fall River Mirror — {label}"
    plain_lines = [subject, ""]
    story_rows = []
    for article in articles:
        title = (article.title or "").strip()
        sentence = story_sentence(article)
        url = _public_url(f"/articles/{article.slug}/")
        plain_lines.extend([title, sentence, url, ""] if sentence else [title, url, ""])
        sentence_html = (
            f'<p style="margin:8px 0 0;font-family:Georgia,Times New Roman,serif;font-size:16px;line-height:1.45;color:#1a1a1a;">{html.escape(sentence)}</p>'
            if sentence
            else ""
        )
        story_rows.append(
            "<tr><td style=\"padding:22px 0;border-top:1px solid #d9d3c7;\">"
            f'<a href="{html.escape(url)}" style="font-family:Georgia,Times New Roman,serif;font-size:22px;line-height:1.25;color:#1a1a1a;text-decoration:none;">{html.escape(title)}</a>'
            f"{sentence_html}"
            f'<p style="margin:12px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.12em;text-transform:uppercase;">'
            f'<a href="{html.escape(url)}" style="color:#1e4d8c;text-decoration:none;">Read the story</a></p>'
            "</td></tr>"
        )
    plain_lines.extend(["Unsubscribe:", unsubscribe_url])
    plain = "\n".join(plain_lines)
    html_body = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;background:#f4f1ea;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f1ea;">
    <tr><td align="center" style="padding:28px 16px;">
      <table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%;background:#fffef9;border:1px solid #1a1a1a;">
        <tr><td style="padding:28px 28px 8px;border-top:4px solid #1a1a1a;text-align:center;">
          <img src="cid:masthead" alt="Fall River Mirror" width="420" style="display:block;margin:0 auto;width:100%;max-width:420px;height:auto;border:0;">
          <p style="margin:10px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:11px;letter-spacing:0.16em;text-transform:uppercase;color:#5c584f;">We'll try to find the truth</p>
        </td></tr>
        <tr><td style="padding:16px 28px 0;border-top:1px solid #1a1a1a;">
          <p style="margin:0;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.14em;text-transform:uppercase;color:#1e4d8c;">{html.escape(label)}</p>
        </td></tr>
        <tr><td style="padding:0 28px 8px;">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
            {''.join(story_rows)}
          </table>
        </td></tr>
        <tr><td style="padding:18px 28px 28px;border-top:1px solid #1a1a1a;">
          <p style="margin:0;font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:1.5;color:#5c584f;">
            <a href="{html.escape(unsubscribe_url)}" style="color:#5c584f;">Unsubscribe</a>
          </p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
    return subject, plain, html_body


def _deliver(subject: str, plain: str, html_body: str, recipient: str) -> None:
    message = EmailMultiAlternatives(
        subject,
        plain,
        settings.DEFAULT_FROM_EMAIL,
        [recipient],
    )
    message.attach_alternative(html_body, "text/html")
    masthead = MIMEImage(MASTHEAD_PNG.read_bytes(), _subtype="png")
    masthead.add_header("Content-ID", "<masthead>")
    masthead.add_header("Content-Disposition", "inline", filename="masthead.png")
    message.attach(masthead)
    message.send()


def week_articles(*, now=None):
    moment = now or timezone.now()
    cutoff = moment - timedelta(days=7)
    return list(
        Article.objects.exclude(title="")
        .exclude(title__isnull=True)
        .filter(published_at__gte=cutoff)
        .order_by("-published_at", "-id")[:12]
    )


def send_weekly(*, now=None) -> dict:
    """One message per subscribed reader. Skips the week when nothing was published."""
    articles = week_articles(now=now)
    if not articles:
        return {"sent": 0, "failed": 0, "reason": "no articles"}
    sent = 0
    failed = 0
    subscribers = UserProfile.objects.filter(is_subscribed=True).select_related("user")
    for profile in subscribers:
        email = (profile.user.email or "").strip()
        if not email:
            continue
        if not profile.unsubscribe_token:
            profile.unsubscribe_token = _new_token()
            profile.save(update_fields=["unsubscribe_token"])
        stop = _public_url(f"/mailing-list/unsubscribe/?token={profile.unsubscribe_token}")
        subject, plain, html_body = render_issue(articles, stop, now=now)
        try:
            _deliver(subject, plain, html_body, email)
        except Exception:
            failed += 1
            continue
        sent += 1
    return {"sent": sent, "failed": failed, "reason": ""}
