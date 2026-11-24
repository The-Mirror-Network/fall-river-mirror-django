"""Typesense index and query helpers for the ``articles`` collection."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from django.conf import settings

COLLECTION_NAME = "articles"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_MDY_RE = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})$")
_ISO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})")

ARTICLES_SCHEMA: dict[str, Any] = {
    "name": COLLECTION_NAME,
    "fields": [
        {"name": "id", "type": "string"},
        {"name": "slug", "type": "string"},
        {"name": "title", "type": "string", "infix": True},
        {"name": "content", "type": "string"},
        {"name": "category", "type": "string", "facet": True},
        {"name": "meeting_date", "type": "string", "optional": True},
        {"name": "meeting_date_ts", "type": "int64"},
        {"name": "published_at", "type": "int64"},
    ],
    "default_sorting_field": "meeting_date_ts",
}


class TypesenseUnavailable(Exception):
    """Typesense could not be reached or returned an error."""


@dataclass
class SearchHit:
    slug: str
    title: str
    summary: str
    category: str
    published_at: str
    meeting_date: str = ""


@dataclass
class SearchPage:
    items: list[SearchHit] = field(default_factory=list)
    found: int = 0
    page: int = 1
    page_size: int = 15
    total_pages: int = 0
    error: str = ""


def collection_name() -> str:
    try:
        configured = getattr(settings, "TYPESENSE_ARTICLES_COLLECTION", "")
    except Exception:
        return COLLECTION_NAME
    return configured or COLLECTION_NAME


def meeting_date_sort_value(raw: str) -> int:
    """Return YYYYMMDD so Typesense can sort newest meeting first. Missing dates are 0."""
    value = (raw or "").strip()
    if not value:
        return 0
    mdy = _MDY_RE.match(value)
    if mdy:
        month, day, year = int(mdy.group(1)), int(mdy.group(2)), int(mdy.group(3))
    else:
        iso = _ISO_RE.match(value)
        if not iso:
            return 0
        year, month, day = int(iso.group(1)), int(iso.group(2)), int(iso.group(3))
    try:
        datetime(year, month, day)
    except ValueError:
        return 0
    return year * 10000 + month * 100 + day


def strip_html(text: str) -> str:
    return _WS_RE.sub(" ", _TAG_RE.sub(" ", text or "")).strip()


def snippet_html(text: str) -> str:
    """Keep Typesense ``<mark>`` wrappers; strip every other tag."""
    if not text:
        return ""
    protected = re.sub(r"<mark\b[^>]*>", "\x00M\x00", text, flags=re.I)
    protected = re.sub(r"</mark>", "\x00/M\x00", protected, flags=re.I)
    return (
        strip_html(protected)
        .replace("\x00M\x00", "<mark>")
        .replace("\x00/M\x00", "</mark>")
    )


def document_from_article(article) -> dict[str, Any] | None:
    from api.models.category import category_name

    title = (article.title or "").strip()
    if not title:
        return None
    published = article.published_at
    if published is not None:
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        published_ts = int(published.timestamp())
    else:
        published_ts = 0
    transcript = getattr(article, "transcript", None)
    meeting_date = ""
    if transcript is not None:
        meeting_date = (transcript.meeting_date or "").strip()
    return {
        "id": str(article.pk),
        "slug": article.slug or "",
        "title": title,
        "content": strip_html(article.content or ""),
        "category": category_name(article) or "",
        "meeting_date": meeting_date,
        "meeting_date_ts": meeting_date_sort_value(meeting_date),
        "published_at": published_ts,
    }


def get_typesense_client():
    import typesense

    return typesense.Client(
        {
            "nodes": [
                {
                    "host": settings.TYPESENSE_HOST,
                    "port": str(settings.TYPESENSE_PORT),
                    "protocol": settings.TYPESENSE_PROTOCOL,
                }
            ],
            "api_key": settings.TYPESENSE_API_KEY,
            "connection_timeout_seconds": 2,
        }
    )


def _field_sig(schema: dict[str, Any]) -> list[tuple]:
    return [
        (
            str(f.get("name")),
            str(f.get("type")),
            bool(f.get("facet")),
            bool(f.get("infix")),
        )
        for f in schema.get("fields") or []
    ]


def titled_articles_queryset():
    from api.models import Article

    return (
        Article.objects.exclude(title="")
        .exclude(title__isnull=True)
        .select_related("category", "transcript")
    )


def sync_articles_collection(client=None) -> tuple[Any, bool]:
    """Create the articles collection. Recreates it when the field list differs.

    Returns ``(client, wiped)`` — ``wiped`` is True when the collection was
    created or replaced and therefore has no documents yet.
    """
    from typesense.exceptions import ObjectNotFound

    client = client or get_typesense_client()
    name = collection_name()
    schema = {**ARTICLES_SCHEMA, "name": name}
    try:
        existing = client.collections[name].retrieve()
    except ObjectNotFound:
        existing = None
    if existing is not None:
        if _field_sig(existing) == _field_sig(schema):
            return client, False
        client.collections[name].delete()
    client.collections.create(schema)
    return client, True


def ensure_articles_collection(client=None):
    """Create the articles collection, recreating it when the field list differs."""
    client, _wiped = sync_articles_collection(client)
    return client


def index_articles(articles=None, client=None) -> int:
    client, wiped = sync_articles_collection(client)
    if wiped or articles is None:
        articles = titled_articles_queryset()
    name = collection_name()
    docs = []
    for article in articles:
        doc = document_from_article(article)
        if doc is not None:
            docs.append(doc)
    if not docs:
        return 0
    client.collections[name].documents.import_(docs, {"action": "upsert"})
    return len(docs)


def _highlight_snippet(hit: dict[str, Any], field: str) -> str:
    highlight = hit.get("highlight") or {}
    field_hl = highlight.get(field) or {}
    snippet = field_hl.get("snippet") or ""
    if snippet:
        return snippet_html(snippet)
    for entry in hit.get("highlights") or []:
        if entry.get("field") == field:
            return snippet_html(entry.get("snippet") or "")
    return ""


def _published_iso(value: Any) -> str:
    try:
        ts = int(value)
    except (TypeError, ValueError):
        return ""
    if ts <= 0:
        return ""
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def map_search_hits(
    raw: dict[str, Any], page: int = 1, page_size: int = 15
) -> SearchPage:
    items: list[SearchHit] = []
    for hit in raw.get("hits") or []:
        doc = hit.get("document") or {}
        summary = (
            _highlight_snippet(hit, "content")
            or _highlight_snippet(hit, "title")
            or strip_html(doc.get("content") or "")[:200]
        )
        items.append(
            SearchHit(
                slug=str(doc.get("slug") or ""),
                title=str(doc.get("title") or ""),
                summary=summary,
                category=str(doc.get("category") or ""),
                published_at=_published_iso(doc.get("published_at")),
                meeting_date=str(doc.get("meeting_date") or "").strip(),
            )
        )
    try:
        found = int(raw.get("found") or 0)
    except (TypeError, ValueError):
        found = len(items)
    size = max(1, int(page_size or 15))
    current = max(1, int(page or 1))
    total_pages = max(1, (found + size - 1) // size) if found else 0
    return SearchPage(
        items=items,
        found=found,
        page=current,
        page_size=size,
        total_pages=total_pages,
    )


def category_filter_by(names: list[str] | None) -> str:
    """Typesense ``filter_by`` for one or more category names (backtick-escaped)."""
    cleaned: list[str] = []
    for raw in names or []:
        name = (raw or "").strip()
        if not name:
            continue
        cleaned.append(name.replace("\\", "\\\\").replace("`", "\\`"))
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return f"category:=`{cleaned[0]}`"
    joined = ", ".join(f"`{name}`" for name in cleaned)
    return f"category:=[{joined}]"


def search_params(
    q: str,
    limit: int,
    page: int = 1,
    categories: list[str] | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "q": q,
        "query_by": "title,content",
        "infix": "always,off",
        "sort_by": "meeting_date_ts:desc,published_at:desc",
        "per_page": limit,
        "page": page,
        "exclude_fields": "content",
        "highlight_fields": "title,content",
        "highlight_affix_num_tokens": 16,
    }
    filt = category_filter_by(categories)
    if filt:
        params["filter_by"] = filt
    return params


def search_articles(
    q: str,
    limit: int = 20,
    page: int = 1,
    client=None,
    categories: list[str] | None = None,
) -> SearchPage:
    query = (q or "").strip()
    if not query:
        return SearchPage()
    size = max(1, min(int(limit or 20), 50))
    current = max(1, int(page or 1))
    client = client or get_typesense_client()
    name = collection_name()
    try:
        raw = client.collections[name].documents.search(
            search_params(query, size, current, categories=categories)
        )
    except TypesenseUnavailable:
        raise
    except Exception as exc:
        raise TypesenseUnavailable(str(exc)) from exc
    return map_search_hits(raw, page=current, page_size=size)
