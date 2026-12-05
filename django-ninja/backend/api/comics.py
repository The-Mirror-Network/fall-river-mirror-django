"""Comics are articles with article_type name ``comic``. They stay off the news desks.

In-flight work lives on ``ComicRun`` / ``ComicRunPanel`` until an operator
approves and publishes into the public ``Article`` + ``Art`` shape.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import timedelta
from html import escape
import re
from typing import Sequence

from django.conf import settings
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.text import slugify

from api.models.reference import ArticleType

COMIC_TYPE_NAME = "comic"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_PREVIEW_SALT = "comics-preview-v1"
DEFAULT_SERIES_SLUG = "rats-and-chickens"


class ComicPublishError(Exception):
    def __init__(self, message: str, status: int = 400):
        self.status = status
        super().__init__(message)


def comic_type() -> ArticleType:
    row, _created = ArticleType.objects.get_or_create(
        name=COMIC_TYPE_NAME,
        defaults={"created_at": timezone.now()},
    )
    return row


def is_comic(article) -> bool:
    name = ""
    if getattr(article, "article_type_id", None) and article.article_type:
        name = (article.article_type.name or "").strip()
    return name.lower() == COMIC_TYPE_NAME


def article_kind(article) -> str:
    return "comic" if is_comic(article) else "news"


def comic_q() -> Q:
    return Q(article_type__name__iexact=COMIC_TYPE_NAME)


def apply_kind_filter(qs: QuerySet, kind: str | None) -> QuerySet:
    value = (kind or "news").strip().lower()
    if value == "comic":
        return qs.filter(comic_q())
    if value == "all":
        return qs
    return qs.exclude(comic_q())


def unique_comic_slug(title: str) -> str:
    from api.models.article import Article

    base = slugify(title or "")[:70] or "cartoon"
    slug = base
    n = 2
    while Article.objects.filter(slug=slug).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug


def _plain(text: str) -> str:
    return _WS_RE.sub(" ", _TAG_RE.sub(" ", text or "")).strip()


def _event_line(article) -> str:
    title = (article.title or "").strip()
    detail = _plain(article.bullet_points) or _plain(article.content)
    if detail:
        return f"{title} — {detail[:280]}"
    return title


_DIALOG_LINE_RE = re.compile(r"^([A-Za-z][A-Za-z0-9' .-]{0,30}):\s*(.+)$")


def _caption_html(caption: str) -> str:
    text = (caption or "").strip()
    if not text:
        return ""
    lines = [line.strip() for line in re.split(r"\n+", text) if line.strip()]
    dialog: list[tuple[str, str]] = []
    for line in lines:
        match = _DIALOG_LINE_RE.match(line)
        if match:
            dialog.append((match.group(1).strip(), match.group(2).strip()))
    if len(dialog) >= 2:
        return "".join(
            f'<p class="comic-dialog"><span class="comic-speaker">{escape(speaker)}:</span> '
            f"{escape(line)}</p>"
            for speaker, line in dialog
        )
    parts = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if not parts:
        parts = [text]
    return "".join(f"<p>{escape(part)}</p>" for part in parts)


def _image_bytes(url: str) -> bytes:
    raw = (url or "").strip()
    if raw.startswith("data:") and "," in raw:
        _header, payload = raw.split(",", 1)
        return base64.b64decode(payload)
    raise ComicPublishError("Image generator did not return image bytes.", status=503)


def _anchor_line(anchor) -> str:
    headline = (anchor.anchor_headline or "").strip()
    text = (anchor.anchor_text or anchor.text_to_embed or "").strip()
    meeting = ""
    committee = ""
    transcript = getattr(anchor, "transcript", None)
    if transcript is not None:
        meeting = (transcript.meeting_date or "").strip()
        category = getattr(transcript, "category", None)
        if category is not None:
            committee = (getattr(category, "name", None) or "").strip()
    prefix_parts = []
    if meeting:
        prefix_parts.append(f"[{meeting}]")
    if committee:
        prefix_parts.append(f"({committee})")
    prefix = " ".join(prefix_parts)
    if headline and text:
        body = f"{headline} — {text[:280]}"
    else:
        body = headline or text[:300]
    line = f"{prefix} {body}".strip() if prefix else body
    return line.strip()


def recent_anchor_lines(*, days: int = 7, limit: int = 48) -> list[str]:
    """Anchor lines from the ``days`` most recent meeting dates that have anchors."""
    from django.db.models import Count

    from api.meeting_dates import meeting_date_annotation
    from api.models import Anchor

    if days < 1:
        raise ComicPublishError("days must be at least 1.")
    today = timezone.localdate()
    day_field = meeting_date_annotation("transcript__meeting_date")
    recent_days = (
        Anchor.objects.annotate(_meeting_day=day_field)
        .filter(_meeting_day__isnull=False, _meeting_day__lte=today)
        .values("_meeting_day")
        .annotate(_count=Count("id"))
        .order_by("-_meeting_day")[:days]
    )
    meeting_dates = [row["_meeting_day"] for row in recent_days]
    if not meeting_dates:
        raise ComicPublishError("No anchors on file to build a strip.")
    rows = (
        Anchor.objects.select_related("transcript", "transcript__category")
        .annotate(_meeting_day=day_field)
        .filter(_meeting_day__in=meeting_dates)
        .exclude(anchor_text="")
        .order_by("-_meeting_day", "-id")[:limit]
    )
    lines = [_anchor_line(row) for row in rows if _anchor_line(row)]
    if not lines:
        raise ComicPublishError(
            f"No usable anchors from the {len(meeting_dates)} most recent meeting days."
        )
    return lines


def week_event_lines(*, from_id: int | None = None, from_slug: str | None = None) -> list[str]:
    from api.models import Article

    if from_id or from_slug:
        if from_id:
            source = Article.objects.filter(pk=from_id).select_related("article_type").first()
            if source is None:
                raise ComicPublishError(f"No article with id {from_id}", status=404)
        else:
            source = (
                Article.objects.filter(slug=(from_slug or "").strip())
                .select_related("article_type")
                .first()
            )
            if source is None:
                raise ComicPublishError(f"No article with slug {from_slug}", status=404)
        line = _event_line(source)
        if not line:
            raise ComicPublishError("Source article has no title.")
        return [line]
    start = timezone.now() - timedelta(days=7)
    rows = (
        Article.objects.exclude(comic_q())
        .filter(published_at__gte=start)
        .exclude(title="")
        .order_by("-published_at")[:12]
    )
    events = [_event_line(row) for row in rows if _event_line(row)]
    if not events:
        raise ComicPublishError("No news from the past week to riff on.")
    return events


def comic_panels_for(article) -> list[dict] | None:
    """Panel script + image URLs for multi-panel comics."""
    if not is_comic(article):
        return None
    meta = article.comic_meta if isinstance(article.comic_meta, dict) else {}
    raw_panels = meta.get("panels")
    if not isinstance(raw_panels, list) or not raw_panels:
        return None
    from api.models import Art

    dict_rows = [row for row in raw_panels if isinstance(row, dict)]
    last_index = len(dict_rows) - 1
    payload: list[dict] = []
    for index, row in enumerate(dict_rows):
        art_id = row.get("art_id")
        image_url = ""
        if art_id:
            art = Art.objects.filter(pk=art_id).only("id", "image_url", "image_data").first()
            if art is not None:
                image_url = art.image_url or (
                    f"/api/image/{art.pk}" if art.image_data else ""
                )
        stored = row.get("bubble")
        bubble = _bubble_kind(stored)
        if stored in (None, "") and index == last_index:
            bubble = "thought"
        payload.append(
            {
                "speaker": str(row.get("speaker") or "").strip(),
                "dialog": str(row.get("dialog") or "").strip(),
                "scene": str(row.get("scene") or "").strip(),
                "bubble": bubble,
                "image_url": image_url,
            }
        )
    return payload or None


def comic_cover_image_url(article) -> str:
    panels = comic_panels_for(article) or []
    if panels and panels[0].get("image_url"):
        return panels[0]["image_url"]
    return article.image_url_for_api()


def _bubble_kind(value) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"thought", "think", "thinks", "internal"}:
        return "thought"
    return "speech"


def _panels_meta(strip) -> list[dict]:
    return [
        {
            "index": index,
            "speaker": panel.speaker,
            "dialog": panel.dialog,
            "scene": panel.scene,
            "bubble": _bubble_kind(getattr(panel, "bubble", "speech")),
        }
        for index, panel in enumerate(strip.panels)
    ]


def _preview_ttl_seconds() -> int:
    hours = int(getattr(settings, "COMIC_PREVIEW_TOKEN_TTL_HOURS", 72) or 72)
    return max(1, hours) * 3600


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _preview_hmac_key() -> bytes:
    return f"{settings.SECRET_KEY}:{_PREVIEW_SALT}".encode("utf-8")


def _build_hmac_preview_token(run_id: int, issued_at_unix: int) -> str:
    msg = f"{run_id}.{issued_at_unix}"
    digest = hmac.new(_preview_hmac_key(), msg.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{run_id}.{issued_at_unix}.{digest}"


def public_base_url() -> str:
    return (getattr(settings, "DJANGO_PUBLIC_URL", None) or "").rstrip("/")


def preview_path_for(token: str, panel_index: int) -> str:
    return f"/api/comics/preview/{token}/{panel_index}.png"


def absolutize_preview_url(path: str, *, base_url: str | None = None) -> str:
    if path.startswith(("http://", "https://")):
        return path
    base = (base_url if base_url is not None else public_base_url()).rstrip("/")
    if base:
        return f"{base}{path}"
    return path


def issue_preview_token(run) -> str:
    """Mint a new deterministic preview token (rotates issued_at + hash)."""
    issued_at = timezone.now()
    issued_unix = int(issued_at.timestamp())
    token = _build_hmac_preview_token(run.pk, issued_unix)
    run.preview_token_hash = _hash_token(token)
    run.preview_token_issued_at = issued_at
    run.save(update_fields=["preview_token_hash", "preview_token_issued_at", "updated_at"])
    return token


def get_or_issue_preview_token(run) -> str:
    """Reuse a still-valid preview token; mint only when missing or expired."""
    if run.preview_token_hash and run.preview_token_issued_at:
        age = (timezone.now() - run.preview_token_issued_at).total_seconds()
        if age < _preview_ttl_seconds():
            issued_unix = int(run.preview_token_issued_at.timestamp())
            token = _build_hmac_preview_token(run.pk, issued_unix)
            if secrets.compare_digest(run.preview_token_hash, _hash_token(token)):
                return token
    return issue_preview_token(run)


def _verify_hmac_preview_token(raw: str):
    from api.models import ComicRun

    parts = raw.split(".")
    if len(parts) != 3:
        return None
    try:
        run_id = int(parts[0])
        issued_unix = int(parts[1])
    except (TypeError, ValueError):
        return None
    expected = _build_hmac_preview_token(run_id, issued_unix)
    if not secrets.compare_digest(expected, raw):
        return None
    run = ComicRun.objects.filter(pk=run_id).select_related("series").first()
    if run is None or not run.preview_token_hash:
        return None
    if not secrets.compare_digest(run.preview_token_hash, _hash_token(raw)):
        return None
    if run.preview_token_issued_at is None:
        return None
    age = (timezone.now() - run.preview_token_issued_at).total_seconds()
    if age > _preview_ttl_seconds():
        return None
    # issued_at must match the unix embedded in the token
    if int(run.preview_token_issued_at.timestamp()) != issued_unix:
        return None
    return run


def _verify_legacy_preview_token(raw: str):
    """Accept pre-migration TimestampSigner tokens until they expire."""
    from api.models import ComicRun

    try:
        run_id = TimestampSigner(salt=_PREVIEW_SALT).unsign(
            raw, max_age=_preview_ttl_seconds()
        )
    except (BadSignature, SignatureExpired):
        return None
    try:
        pk = int(run_id)
    except (TypeError, ValueError):
        return None
    run = ComicRun.objects.filter(pk=pk).select_related("series").first()
    if run is None or not run.preview_token_hash:
        return None
    if not secrets.compare_digest(run.preview_token_hash, _hash_token(raw)):
        return None
    return run


def verify_preview_token(token: str):
    """Return the ComicRun for a valid preview token, or None (caller should 404)."""
    raw = (token or "").strip()
    if not raw:
        return None
    run = _verify_hmac_preview_token(raw)
    if run is not None:
        return run
    return _verify_legacy_preview_token(raw)


def preview_url_for(
    run,
    panel_index: int,
    token: str | None = None,
    *,
    base_url: str | None = None,
) -> str:
    tok = token or get_or_issue_preview_token(run)
    path = preview_path_for(tok, panel_index)
    return absolutize_preview_url(path, base_url=base_url)


def _script_to_strip(run, creator):
    from app.agent_kit.agents.comic_creators.schemas import ComicPanel, ComicStrip

    script = run.script if isinstance(run.script, dict) else {}
    title = str(script.get("title") or "").strip() or "Untitled"
    panels_raw = script.get("panels") if isinstance(script.get("panels"), list) else []
    panels = []
    for row in panels_raw:
        if not isinstance(row, dict):
            continue
        panels.append(
            ComicPanel(
                speaker=str(row.get("speaker") or "").strip(),
                dialog=str(row.get("dialog") or "").strip(),
                scene=str(row.get("scene") or "").strip(),
                bubble=_bubble_kind(row.get("bubble")),
            )
        )
    return ComicStrip(
        title=title,
        panels=tuple(panels),
        series_name=creator.SERIES_NAME,
    )


def _strip_to_script(strip) -> dict:
    return {
        "title": strip.title,
        "panels": [
            {
                "speaker": p.speaker,
                "dialog": p.dialog,
                "bubble": _bubble_kind(p.bubble),
                "scene": p.scene,
            }
            for p in strip.panels
        ],
    }


def _image_model_name() -> str:
    raw = (getattr(settings, "COMIC_IMAGE_MODEL", None) or "gpt-image-2.6-flare").strip()
    return raw or "gpt-image-2.6-flare"


def _append_feedback(run, entry: dict) -> None:
    log = list(run.feedback_log) if isinstance(run.feedback_log, list) else []
    log.append(entry)
    run.feedback_log = log


def _get_series(series_slug: str):
    from api.models import ComicSeries

    slug = (series_slug or DEFAULT_SERIES_SLUG).strip() or DEFAULT_SERIES_SLUG
    series = ComicSeries.objects.filter(slug=slug, is_active=True).first()
    if series is None:
        raise ComicPublishError(f"Unknown comic series: {slug}", status=404)
    return series


def _get_run(run_id: int):
    from api.models import ComicRun

    run = (
        ComicRun.objects.select_related("series", "article", "approved_by")
        .prefetch_related("panels")
        .filter(pk=run_id)
        .first()
    )
    if run is None:
        raise ComicPublishError(f"No comic run with id {run_id}", status=404)
    return run


def _require_status(run, allowed: set[str], action: str) -> None:
    if run.status not in allowed:
        raise ComicPublishError(
            f"Cannot {action} a run in status {run.status!r}.",
            status=409,
        )


def create_run(
    series_slug: str = DEFAULT_SERIES_SLUG,
    *,
    from_id: int | None = None,
    from_slug: str | None = None,
    draw: bool = False,
):
    """Create a comic run (script). Optionally draw panels. Never publishes."""
    from api.models import ComicRun
    from app.agent_kit.agents.comic_creators import ComicGenerationError, get_comic_creator

    series = _get_series(series_slug)
    creator = get_comic_creator(series.slug)
    try:
        if from_id or from_slug:
            events = week_event_lines(from_id=from_id, from_slug=from_slug)
            draft = creator.draft_from_article(
                events, from_id=from_id, from_slug=from_slug
            )
            source = ComicRun.Source.ARTICLE
            source_meta = {
                "from_id": from_id,
                "from_slug": from_slug,
                "events": list(draft.meta.get("events") or events),
            }
        else:
            anchors = recent_anchor_lines(days=7)
            draft = creator.draft(anchors)
            source = ComicRun.Source.ANCHORS
            source_meta = {
                "anchor_line_count": draft.meta.get("anchor_line_count") or len(anchors),
            }
    except ComicGenerationError as exc:
        raise ComicPublishError(str(exc), status=503) from exc
    except ComicPublishError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ComicPublishError(str(exc), status=503) from exc

    strip = draft.strip
    run = ComicRun.objects.create(
        series=series,
        status=ComicRun.Status.DRAFT,
        source=source,
        source_meta=source_meta,
        storyline=draft.meta.get("storyline"),
        script=_strip_to_script(strip),
        revision=0,
        feedback_log=[],
        error="",
    )
    issue_preview_token(run)
    if draw:
        return draw_run(run.pk)
    return run


def revise_run(run_id: int, feedback: str, panels: Sequence[int] | None = None):
    from api.models import ComicRun
    from app.agent_kit.agents.comic_creators import ComicGenerationError, get_comic_creator

    run = _get_run(run_id)
    _require_status(
        run,
        {ComicRun.Status.DRAFT, ComicRun.Status.IN_REVIEW, ComicRun.Status.APPROVED},
        "revise",
    )
    creator = get_comic_creator(run.series.slug)
    strip = _script_to_strip(run, creator)
    try:
        revised = creator.revise_script(strip, feedback, panels=panels)
    except ComicGenerationError as exc:
        raise ComicPublishError(str(exc), status=503) from exc
    run.script = _strip_to_script(revised)
    run.revision = int(run.revision or 0) + 1
    run.status = ComicRun.Status.DRAFT
    run.approved_at = None
    run.approved_by = None
    run.error = ""
    _append_feedback(
        run,
        {
            "at": timezone.now().isoformat(),
            "action": "revise",
            "feedback": feedback,
            "panels": list(panels) if panels else None,
            "revision": run.revision,
        },
    )
    run.save()
    issue_preview_token(run)
    return run


def draw_run(run_id: int, panels: Sequence[int] | None = None):
    """Draw (or redraw) panels for a run. Moves to in_review when all panels exist."""
    from api.models import Art, ComicRun, ComicRunPanel
    from app.agent_kit.agents.comic_creators import get_comic_creator

    run = _get_run(run_id)
    _require_status(
        run,
        {
            ComicRun.Status.DRAFT,
            ComicRun.Status.IN_REVIEW,
            ComicRun.Status.APPROVED,
        },
        "draw",
    )
    creator = get_comic_creator(run.series.slug)
    strip = _script_to_strip(run, creator)
    if not strip.panels:
        raise ComicPublishError("Strip has no panels to draw.", status=503)

    indices = list(panels) if panels is not None else list(range(len(strip.panels)))
    image_model = _image_model_name()
    run.error = ""
    run.status = ComicRun.Status.DRAFT
    run.approved_at = None
    run.approved_by = None
    run.save(update_fields=["error", "status", "approved_at", "approved_by", "updated_at"])

    for index in indices:
        if index < 0 or index >= len(strip.panels):
            continue
        panel = strip.panels[index]
        drawn = creator.draw_panel(strip, index, image_model=image_model)
        if drawn.get("error") or not drawn.get("image_url"):
            run.error = drawn.get("error") or f"Panel {index + 1} failed."
            run.status = ComicRun.Status.DRAFT
            run.save(update_fields=["error", "status", "updated_at"])
            raise ComicPublishError(run.error, status=503)
        used_model = drawn.get("model") or image_model
        ComicRunPanel.objects.filter(
            run=run, panel_index=index, is_selected=True
        ).update(is_selected=False)
        art = Art.objects.create(
            artist_name=drawn.get("artist") or creator.ARTIST.FULL_NAME,
            title=f"{strip.headline()} — panel {index + 1}",
            prompt=drawn.get("prompt_used") or "",
            medium=drawn.get("medium") or "watercolor",
            aesthetic=drawn.get("aesthetic") or "sunday_strip",
            image_data=_image_bytes(drawn["image_url"]),
            snippet=panel.scene,
            article=None,
            model=used_model,
            created_at=timezone.now(),
        )
        ComicRunPanel.objects.create(
            run=run,
            panel_index=index,
            revision=run.revision,
            art=art,
            is_selected=True,
        )

    selected = {
        p.panel_index: p
        for p in ComicRunPanel.objects.filter(run=run, is_selected=True).select_related(
            "art"
        )
    }
    if all(i in selected and selected[i].art_id for i in range(len(strip.panels))):
        run.status = ComicRun.Status.IN_REVIEW
        run.error = ""
        run.save(update_fields=["status", "error", "updated_at"])
        issue_preview_token(run)
    return _get_run(run.pk)


def _feedback_by(*, user=None, actor: str | None = None):
    if actor:
        return actor
    return getattr(user, "username", None) or getattr(user, "pk", None)


def approve_run(run_id: int, *, user=None, actor: str | None = None):
    from api.models import ComicRun

    run = _get_run(run_id)
    _require_status(run, {ComicRun.Status.IN_REVIEW}, "approve")
    run.status = ComicRun.Status.APPROVED
    run.approved_at = timezone.now()
    run.approved_by = user if getattr(user, "is_authenticated", False) else None
    _append_feedback(
        run,
        {
            "at": run.approved_at.isoformat(),
            "action": "approve",
            "by": _feedback_by(user=user, actor=actor),
        },
    )
    run.save()
    return run


def reject_run(run_id: int, *, reason: str = "", user=None, actor: str | None = None):
    from api.models import ComicRun

    run = _get_run(run_id)
    _require_status(
        run,
        {ComicRun.Status.IN_REVIEW, ComicRun.Status.APPROVED},
        "reject",
    )
    run.status = ComicRun.Status.REJECTED
    _append_feedback(
        run,
        {
            "at": timezone.now().isoformat(),
            "action": "reject",
            "reason": reason or "",
            "by": _feedback_by(user=user, actor=actor),
        },
    )
    run.save()
    return run


def request_changes_run(
    run_id: int, *, feedback: str, user=None, actor: str | None = None
):
    from api.models import ComicRun

    run = _get_run(run_id)
    _require_status(
        run,
        {ComicRun.Status.IN_REVIEW, ComicRun.Status.APPROVED},
        "request changes",
    )
    if not (feedback or "").strip():
        raise ComicPublishError("Feedback is required to request changes.", status=400)
    run.status = ComicRun.Status.DRAFT
    run.approved_at = None
    run.approved_by = None
    _append_feedback(
        run,
        {
            "at": timezone.now().isoformat(),
            "action": "request_changes",
            "feedback": feedback,
            "by": _feedback_by(user=user, actor=actor),
        },
    )
    run.save()
    return run


def publish_run(run_id: int) -> dict:
    """Promote an approved run to a public Article + panel Art rows."""
    from api.models import Art, ComicRun, ComicRunPanel

    run = _get_run(run_id)
    _require_status(run, {ComicRun.Status.APPROVED}, "publish")
    script = run.script if isinstance(run.script, dict) else {}
    title = str(script.get("title") or "").strip() or "Untitled"
    series_name = run.series.name
    headline = (
        title
        if title.lower().startswith(series_name.lower())
        else f"{series_name}: {title}"
    )
    panels_raw = script.get("panels") if isinstance(script.get("panels"), list) else []
    selected = {
        p.panel_index: p
        for p in ComicRunPanel.objects.filter(run=run, is_selected=True).select_related(
            "art"
        )
    }
    panel_rows: list[dict] = []
    for index, row in enumerate(panels_raw):
        if not isinstance(row, dict):
            continue
        panel_row = {
            "index": index,
            "speaker": str(row.get("speaker") or "").strip(),
            "dialog": str(row.get("dialog") or "").strip(),
            "scene": str(row.get("scene") or "").strip(),
            "bubble": _bubble_kind(row.get("bubble")),
        }
        link = selected.get(index)
        if link and link.art_id:
            panel_row["art_id"] = link.art_id
        panel_rows.append(panel_row)

    meta = {
        "source": run.source,
        **(run.source_meta if isinstance(run.source_meta, dict) else {}),
        "storyline": run.storyline,
        "panels": panel_rows,
        "format": "multi_panel",
        "series": run.series.slug,
        "run_id": run.pk,
    }
    # Drop internal-only keys that duplicate.
    meta.pop("events", None) if run.source != "article" else None
    scene = panel_rows[0]["scene"] if panel_rows else ""

    from api.models import Article

    comic = Article.objects.create(
        title=headline,
        content="",
        bullet_points=scene,
        comic_meta=meta,
        published_at=timezone.now(),
        article_type=comic_type(),
        slug=unique_comic_slug(headline),
    )

    selected_art_ids = set()
    for index, link in selected.items():
        if link.art_id:
            selected_art_ids.add(link.art_id)
            Art.objects.filter(pk=link.art_id).update(article=comic)

    # Delete unused preview art for this run.
    unused = ComicRunPanel.objects.filter(run=run, is_selected=False).exclude(
        art_id__isnull=True
    )
    unused_ids = [p.art_id for p in unused if p.art_id and p.art_id not in selected_art_ids]
    if unused_ids:
        Art.objects.filter(pk__in=unused_ids, article__isnull=True).delete()

    run.article = comic
    run.status = ComicRun.Status.PUBLISHED
    run.published_at = timezone.now()
    run.save(update_fields=["article", "status", "published_at", "updated_at"])

    return {
        "id": comic.pk,
        "slug": comic.slug,
        "title": headline,
        "url": f"/articles/{comic.slug}/",
        "image": bool(selected_art_ids),
        "panel_count": len(panel_rows),
        "comic_meta": comic.comic_meta,
        "comic_panels": comic_panels_for(comic),
        "run_id": run.pk,
        "status": run.status,
    }


def approve_and_publish(run_id: int, *, user=None) -> dict:
    approve_run(run_id, user=user)
    return publish_run(run_id)


def run_to_api_dict(
    run,
    *,
    include_token: bool = True,
    base_url: str | None = None,
) -> dict:
    """Serialize a ComicRun for API responses (no public Article yet)."""
    token = None
    if include_token:
        token = get_or_issue_preview_token(run)
    script = run.script if isinstance(run.script, dict) else {}
    panels_out = []
    panels_raw = script.get("panels") if isinstance(script.get("panels"), list) else []
    selected = {
        p.panel_index: p
        for p in run.panels.filter(is_selected=True).select_related("art")
    }
    for index, row in enumerate(panels_raw):
        if not isinstance(row, dict):
            continue
        preview = None
        preview_path = None
        if token:
            preview_path = preview_path_for(token, index)
            preview = absolutize_preview_url(preview_path, base_url=base_url)
        link = selected.get(index)
        panels_out.append(
            {
                "index": index,
                "speaker": str(row.get("speaker") or "").strip(),
                "dialog": str(row.get("dialog") or "").strip(),
                "scene": str(row.get("scene") or "").strip(),
                "bubble": _bubble_kind(row.get("bubble")),
                "preview_url": preview,
                "preview_path": preview_path,
                "art_id": link.art_id if link else None,
            }
        )
    title = str(script.get("title") or "").strip()
    series_name = run.series.name
    headline = (
        title
        if not title or title.lower().startswith(series_name.lower())
        else f"{series_name}: {title}"
    )
    return {
        "run_id": run.pk,
        "id": None,
        "slug": None,
        "url": None,
        "title": headline or title,
        "status": run.status,
        "series": run.series.slug,
        "revision": run.revision,
        "source": run.source,
        "source_meta": run.source_meta,
        "storyline": run.storyline,
        "script": script,
        "panels": panels_out,
        "panel_count": len(panels_out),
        "error": run.error or None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "approved_at": run.approved_at.isoformat() if run.approved_at else None,
        "published_at": run.published_at.isoformat() if run.published_at else None,
        "image": any(p.get("art_id") for p in panels_out),
    }


def list_runs(
    *,
    status: str = "in_review",
    limit: int = 10,
    base_url: str | None = None,
) -> list[dict]:
    from api.models import ComicRun

    status_value = (status or ComicRun.Status.IN_REVIEW).strip() or ComicRun.Status.IN_REVIEW
    limit = max(1, min(int(limit or 10), 50))
    qs = (
        ComicRun.objects.filter(status=status_value)
        .select_related("series")
        .prefetch_related("panels")
        .order_by("-created_at")[:limit]
    )
    return [run_to_api_dict(run, base_url=base_url) for run in qs]


def list_series() -> list[dict]:
    from api.models import ComicSeries

    rows = ComicSeries.objects.all().order_by("name")
    return [
        {
            "slug": series.slug,
            "name": series.name,
            "is_active": series.is_active,
            "panel_count": series.panel_count,
            "creator_name": series.creator_name,
            "artist_name": series.artist_name,
        }
        for series in rows
    ]


def art_is_unpublished_comic_preview(art) -> bool:
    """True when art is only attached to an unpublished comic run."""
    if art is None:
        return False
    if getattr(art, "article_id", None):
        return False
    from api.models import ComicRunPanel

    return ComicRunPanel.objects.filter(art_id=art.pk).exists()


def publish_rats_and_chickens(
    *,
    from_id: int | None = None,
    from_slug: str | None = None,
    no_image: bool = False,
) -> dict:
    """Create a Rats and Chickens run and optionally draw it.

    Stops at ``in_review`` (or ``draft`` when ``no_image``). Does **not**
    create a public Article — call approve + publish separately.
    """
    run = create_run(
        DEFAULT_SERIES_SLUG,
        from_id=from_id,
        from_slug=from_slug,
        draw=not no_image,
    )
    return run_to_api_dict(run)
