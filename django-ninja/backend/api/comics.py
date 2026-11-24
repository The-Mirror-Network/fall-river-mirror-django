"""Comics are articles with article_type name ``comic``. They stay off the news desks."""

from __future__ import annotations

import base64
from datetime import timedelta
from html import escape
import re

from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.text import slugify

from api.models.reference import ArticleType

COMIC_TYPE_NAME = "comic"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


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


def publish_rats_and_chickens(
    *,
    from_id: int | None = None,
    from_slug: str | None = None,
    no_image: bool = False,
) -> dict:
    """Write this week's Rats and Chickens strip and optionally draw it."""
    from api.models import Art, Article
    from app.agent_kit.agents.artists.walt_medeiros import WaltMedeiros

    artist = WaltMedeiros()
    try:
        if from_id or from_slug:
            events = week_event_lines(from_id=from_id, from_slug=from_slug)
            draft = artist.draft_from_events(
                events, from_id=from_id, from_slug=from_slug
            )
        else:
            anchors = recent_anchor_lines(days=7)
            draft = artist.build_strip_from_anchors(anchors)
    except ValueError as exc:
        raise ComicPublishError(str(exc), status=503) from exc
    strip = draft.strip
    headline = strip.headline()
    panel_rows = _panels_meta(strip)
    meta = {**draft.meta, "panels": panel_rows, "format": "multi_panel"}
    comic = Article.objects.create(
        title=headline,
        content="",
        bullet_points=strip.scene,
        comic_meta=meta,
        published_at=timezone.now(),
        article_type=comic_type(),
        slug=unique_comic_slug(headline),
    )
    result = {
        "id": comic.pk,
        "slug": comic.slug,
        "title": headline,
        "url": f"/articles/{comic.slug}/",
        "image": False,
        "panel_count": len(strip.panels),
        "comic_meta": meta,
        "comic_panels": comic_panels_for(comic),
    }
    if no_image:
        return result
    if not strip.panels:
        raise ComicPublishError("Strip has no panels to draw.", status=503)
    for index, panel in enumerate(strip.panels):
        drawn = artist.generate_panel_image(
            title=headline,
            scene=panel.scene,
            panel_number=index + 1,
            panel_total=len(strip.panels),
        )
        if drawn.get("error") or not drawn.get("image_url"):
            raise ComicPublishError(
                drawn.get("error") or f"Panel {index + 1} failed for {comic.slug}.",
                status=503,
            )
        art = Art.objects.create(
            artist_name=drawn.get("artist") or "Walt Medeiros",
            title=f"{headline} — panel {index + 1}",
            prompt=drawn.get("prompt_used") or "",
            medium=drawn.get("medium") or "watercolor",
            aesthetic=drawn.get("aesthetic") or "sunday_strip",
            image_data=_image_bytes(drawn["image_url"]),
            snippet=panel.scene,
            article=comic,
            model="gpt-image-1",
            created_at=timezone.now(),
        )
        panel_rows[index]["art_id"] = art.pk
    comic.comic_meta = {**meta, "panels": panel_rows}
    comic.save(update_fields=["comic_meta"])
    result["image"] = True
    result["comic_meta"] = comic.comic_meta
    result["comic_panels"] = comic_panels_for(comic)
    return result
