import logging
import re

from django.db.models import Case, Count, DateField, F, Prefetch, Q, Value, When
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.utils.text import slugify
from ninja import Field, NinjaAPI, Schema
from pydantic import ConfigDict
from ninja.errors import HttpError

from api.clip_export import (
    ClipExportError,
    FfmpegMissing,
    convert_uploads_to_facebook_mp4,
    uploads_from_request,
)
from api.chat_answer import write_answer
from api.chat_gate import get_or_create_reader, normalize_email, set_chat_gate_cookie, touch_reader
from api.chat_plan import banter_reply, plan_question, referential_followup
from api.comics import apply_kind_filter, article_kind, comic_cover_image_url, comic_panels_for, comic_q, is_comic
from api.markets import cached_quotes
from api.weather import cached_conditions
from api.document_search import civic_pdf_path, search_civic_documents
from api.embeddings import EmbeddingError, embed_query
from api.meeting_dates import ToDate
from api.models import Article, Art, Category
from api.models.category import UNCATEGORIZED_NAME, category_name
from api.auth_routes import router as auth_router
from api.mailing_routes import router as mailing_router
from api.ops import register_ops
from api.rag_constants import ALL_SOURCES, CHAT_DEFAULT_HITS, CHAT_MAX_HITS
from api.retrieve import attach_articles, attach_mentioned_meetings, chat_subject, retrieve
from api.typesense_articles import TypesenseUnavailable, search_articles
from culture.api import router as culture_router

api = NinjaAPI(title="Fall River Mirror", version="0.1.0")
register_ops(api)
api.add_router("/auth", auth_router)
api.add_router("/mailing-list", mailing_router)
api.add_router("/culture", culture_router)
logger = logging.getLogger(__name__)


# Default public listing: newest meeting first (transcript.meeting_date is MM-DD-YYYY text).
_MEETING_DATE_SORT = Case(
    When(
        transcript__meeting_date__regex=r"^\d{1,2}-\d{1,2}-\d{4}$",
        then=ToDate(F("transcript__meeting_date"), Value("MM-DD-YYYY")),
    ),
    default=None,
    output_field=DateField(),
)


class ArticleOut(Schema):
    slug: str
    title: str
    summary: str
    published_at: str
    meeting_date: str
    image_url: str
    section: str
    category: str
    committee: str  # back-compat alias of category
    read_minutes: int
    kind: str = "news"
    comic_panels: list[dict] | None = None


class ArticleDetailOut(ArticleOut):
    content: str
    journalist: str
    youtube_id: str
    comic_meta: dict | None = None


class ArticlePageOut(Schema):
    items: list[ArticleOut]
    page: int
    page_size: int
    total: int
    total_pages: int


class CategoryOut(Schema):
    name: str
    slug: str
    article_count: int


class MarketQuoteOut(Schema):
    label: str
    symbol: str
    price: float
    change_pct: float


class MarketsOut(Schema):
    items: list[MarketQuoteOut]
    error: str = ""


class WeatherOut(Schema):
    location: str = ""
    temp_f: int | None = None
    high_f: int | None = None
    low_f: int | None = None
    condition: str = ""
    error: str = ""


class SearchHitOut(Schema):
    slug: str
    title: str
    summary: str
    category: str
    published_at: str
    meeting_date: str = ""
    image_url: str = ""
    kind: str = "article"
    page_number: int | None = None
    row_id: int | None = None


class SearchOut(Schema):
    items: list[SearchHitOut]
    found: int
    page: int = 1
    page_size: int = 15
    total_pages: int = 0
    error: str = ""


RETRIEVE_BODY_EXAMPLE = {
    "q": "pickleball courts",
    "sources": ["anchors", "articles"],
    "k": 8,
}


class RetrieveIn(Schema):
    model_config = ConfigDict(json_schema_extra={"example": RETRIEVE_BODY_EXAMPLE})

    q: str = Field(..., examples=["pickleball courts"])
    sources: list[str] | None = Field(default=None, examples=[["anchors", "articles"]])
    k: int = Field(default=8, examples=[8])


class RetrieveHitOut(Schema):
    source: str
    text: str
    citation: str
    score: float
    meeting_date: str = ""
    committee: str = ""
    row_id: int
    youtube_id: str = ""
    timestamp: str = ""
    timestamp_seconds: int | None = None
    article_slug: str = ""
    article_title: str = ""


class RetrieveOut(Schema):
    items: list[RetrieveHitOut]
    error: str = ""


class ChatTurnIn(Schema):
    role: str
    text: str


class ChatIn(Schema):
    q: str
    sources: list[str] | None = None
    k: int = CHAT_DEFAULT_HITS
    history: list[ChatTurnIn] | None = None


class ChatOut(Schema):
    answer: str
    items: list[RetrieveHitOut]
    error: str = ""
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    context_window: int = 0


class ChatGateIn(Schema):
    email: str


class ChatGateOut(Schema):
    unlocked: bool
    email: str = ""
    error: str = ""


def _normalize_sources(sources: list[str] | None) -> list[str]:
    if not sources:
        return list(ALL_SOURCES)
    wanted = []
    for raw in sources:
        key = (raw or "").strip().lower()
        if key in ALL_SOURCES and key not in wanted:
            wanted.append(key)
    return wanted or list(ALL_SOURCES)


def _hit_out(hit) -> RetrieveHitOut:
    return RetrieveHitOut(
        source=hit.source,
        text=hit.text,
        citation=hit.citation,
        score=hit.score,
        meeting_date=hit.meeting_date,
        committee=hit.committee,
        row_id=hit.row_id,
        youtube_id=hit.youtube_id,
        timestamp=hit.timestamp,
        timestamp_seconds=hit.timestamp_seconds,
        article_slug=hit.article_slug,
        article_title=hit.article_title,
    )


# Homepage desks (category name variants).
DESK_FILTERS = {
    "city_council": Q(category__name__icontains="City Council"),
    "school": (
        Q(category__name__icontains="School Committee")
        | Q(category__name__icontains="School Department")
    ),
    "historical": (
        Q(category__name__icontains="Historical Commission")
        | Q(category__name__icontains="Historic District Commission")
        | Q(category__name__icontains="Historical District Commission")
    ),
    "public_safety": Q(category__name__icontains="Public Safety"),
    "sports": Q(category__name__iexact="Sports"),
}


def _article_queryset():
    artwork_prefetch = Prefetch(
        "artworks",
        queryset=Art.objects.filter(
            Q(image_data__isnull=False) | ~Q(image_url="")
        )
        .only("id", "image_url", "article_id")
        .order_by("-id"),
        to_attr="prefetched_artworks",
    )
    return (
        Article.objects.exclude(title="")
        .exclude(title__isnull=True)
        .select_related("article_type", "journalist", "transcript", "category")
        .prefetch_related(artwork_prefetch)
        .annotate(meeting_date_sort=_MEETING_DATE_SORT)
        .order_by(F("meeting_date_sort").desc(nulls_last=True), "-published_at", "-id")
    )


def _desk_filter(desks: str | None) -> Q | None:
    if not desks:
        return None
    combined: Q | None = None
    for raw in desks.split(","):
        key = raw.strip().lower()
        clause = DESK_FILTERS.get(key)
        if clause is None:
            continue
        combined = clause if combined is None else (combined | clause)
    return combined


def _search_meta_by_slug(slugs: list[str]) -> dict[str, dict[str, str]]:
    if not slugs:
        return {}
    artwork_prefetch = Prefetch(
        "artworks",
        queryset=Art.objects.filter(
            Q(image_data__isnull=False) | ~Q(image_url="")
        )
        .only("id", "image_url", "article_id")
        .order_by("-id"),
        to_attr="prefetched_artworks",
    )
    rows = (
        Article.objects.filter(slug__in=slugs)
        .select_related("transcript")
        .prefetch_related(artwork_prefetch)
    )
    meta: dict[str, dict[str, str]] = {}
    for article in rows:
        meeting_date = ""
        if article.transcript_id and article.transcript:
            meeting_date = (article.transcript.meeting_date or "").strip()
        meta[article.slug] = {
            "meeting_date": meeting_date,
            "image_url": article.image_url_for_api(),
        }
    return meta


def _serialize_article(article: Article) -> ArticleOut:
    category = category_name(article)
    meeting_date = ""
    if article.transcript_id and article.transcript:
        meeting_date = (article.transcript.meeting_date or "").strip()
    return ArticleOut(
        slug=article.slug,
        title=article.title,
        summary="" if is_comic(article) else article.summary_for_api(),
        published_at=article.published_at.isoformat() if article.published_at else "",
        meeting_date=meeting_date,
        image_url=comic_cover_image_url(article)
        if is_comic(article)
        else article.image_url_for_api(),
        section=category or article.section_label(),
        category=category,
        committee=category,
        read_minutes=article.read_minutes(),
        kind=article_kind(article),
        comic_panels=comic_panels_for(article) if is_comic(article) else None,
    )


def _serialize_article_detail(article: Article) -> ArticleDetailOut:
    base = _serialize_article(article)
    return ArticleDetailOut(
        slug=base.slug,
        title=base.title,
        summary=base.summary,
        published_at=base.published_at,
        meeting_date=base.meeting_date,
        image_url=base.image_url,
        section=base.section,
        category=base.category,
        committee=base.committee,
        read_minutes=base.read_minutes,
        content=article.content or "",
        journalist=article.journalist.full_name if article.journalist_id else "",
        youtube_id=(article.youtube_id or "").strip(),
        kind=base.kind,
        comic_meta=article.comic_meta if is_comic(article) else None,
        comic_panels=base.comic_panels,
    )


def _paginate(qs, page: int, page_size: int) -> ArticlePageOut:
    size = max(1, min(page_size, 50))
    total = qs.count()
    total_pages = max(1, (total + size - 1) // size) if total else 0
    current = page if page >= 1 else 1
    if total_pages and current > total_pages:
        current = total_pages
    offset = (current - 1) * size if total else 0
    items = [_serialize_article(article) for article in qs[offset : offset + size]]
    return ArticlePageOut(
        items=items,
        page=current if total else 1,
        page_size=size,
        total=total,
        total_pages=total_pages,
    )


@api.get("/health", tags=["newspaper"])
def health(request):
    return {"status": "ok", "stack": "django-ninja", "pipeline": "in-process"}


@api.post("/clips/facebook-mp4", tags=["newspaper"])
def clips_facebook_mp4(request):
    """Transcode one or more recorded clips to a single H.264/AAC MP4."""
    uploads = uploads_from_request(request)
    if not uploads:
        raise HttpError(422, "file is required")
    try:
        payload = convert_uploads_to_facebook_mp4(uploads)
    except FfmpegMissing as exc:
        raise HttpError(503, str(exc)) from exc
    except ClipExportError as exc:
        raise HttpError(400, str(exc)) from exc
    return HttpResponse(payload, content_type="video/mp4")


@api.get("/markets", response=MarketsOut, tags=["newspaper"])
def markets(request):
    """Delayed BTC, gold, index, and ETF quotes for the masthead ticker."""
    items, error = cached_quotes()
    return MarketsOut(
        items=[
            MarketQuoteOut(
                label=quote.label,
                symbol=quote.symbol,
                price=quote.price,
                change_pct=quote.change_pct,
            )
            for quote in items
        ],
        error=error,
    )


@api.get("/weather", response=WeatherOut, tags=["newspaper"])
def weather(request):
    """Fall River conditions for the masthead weather chip."""
    conditions, error = cached_conditions()
    if conditions is None:
        return WeatherOut(error=error or "Weather unavailable")
    return WeatherOut(
        location=conditions.location,
        temp_f=conditions.temp_f,
        high_f=conditions.high_f,
        low_f=conditions.low_f,
        condition=conditions.condition,
        error=error,
    )


@api.post("/retrieve", response={200: RetrieveOut, 503: RetrieveOut}, tags=["rag"])
def retrieve_records(request, payload: RetrieveIn):
    question = (payload.q or "").strip()
    if not question:
        return RetrieveOut(items=[])
    try:
        vector = embed_query(question)
    except EmbeddingError as exc:
        return 503, RetrieveOut(items=[], error=str(exc) or "Embedding unavailable")
    hits = retrieve(
        vector,
        sources=_normalize_sources(payload.sources),
        k=max(1, min(payload.k, 20)),
        keyword_text=question,
    )
    return RetrieveOut(items=[_hit_out(hit) for hit in hits])


@api.get("/chat/gate", response=ChatGateOut, tags=["rag"])
def chat_gate_status(request):
    if request.user.is_authenticated:
        return ChatGateOut(unlocked=True, email=request.user.email or "")
    return ChatGateOut(unlocked=False, email="")


@api.post("/chat/gate", tags=["rag"])
def chat_gate_unlock(request, payload: ChatGateIn):
    try:
        email = normalize_email(payload.email)
    except ValueError as exc:
        return JsonResponse(
            {"unlocked": False, "email": "", "error": str(exc)},
            status=400,
        )
    user, _created = get_or_create_reader(email)
    touch_reader(user)
    response = JsonResponse({"unlocked": True, "email": email, "error": ""})
    set_chat_gate_cookie(response, email)
    return response


@api.post("/chat", response={200: ChatOut, 401: ChatOut, 503: ChatOut}, tags=["rag"])
def chat(request, payload: ChatIn):
    if not request.user.is_authenticated:
        return 401, ChatOut(
            answer="",
            items=[],
            error="Sign in to use chat.",
        )
    question = (payload.q or "").strip()
    if not question:
        return ChatOut(answer="Ask a question about Fall River meetings.", items=[])
    social = banter_reply(question)
    if social:
        return ChatOut(answer=social, items=[])
    plan = plan_question(question, history=payload.history)
    sources = _normalize_sources(payload.sources)
    limit = max(1, min(payload.k, CHAT_MAX_HITS))
    if plan.search_text == "" and (plan.date_from or plan.date_to):
        limit = max(limit, 32)
    if (
        plan.date_from
        and plan.date_to
        and (plan.date_to - plan.date_from).days >= 28
    ):
        limit = max(limit, 56)
    if plan.date_from is None and plan.date_to is None:
        limit = max(limit, 64)
    if re.search(r"\bhow many\b|\bin total\b|\bentire time\b", question, re.I):
        limit = max(limit, CHAT_MAX_HITS)
    vector = None
    subject_question = (
        plan.search_text
        if referential_followup(question) and (plan.search_text or "").strip()
        else question
    )
    # Date-only asks ("what happened this week?") have no subject — browse the
    # window without embedding residual words like "week".
    if not (plan.search_text or "").strip() and (plan.date_from or plan.date_to):
        embed_text = ""
        keyword_text = ""
    else:
        embed_text = (
            chat_subject(subject_question, plan.search_text)
            or (plan.search_text or "").strip()
            or question.strip()
        )
        keyword_text = embed_text or question
    if embed_text:
        try:
            vector = embed_query(embed_text)
        except EmbeddingError:
            logger.warning("chat embedding unavailable; searching by keywords")
            vector = None
    try:
        hits = retrieve(
            vector,
            sources=sources,
            k=limit,
            date_from=plan.date_from,
            date_to=plan.date_to,
            keyword_text=keyword_text,
        )
        written = write_answer(question, plan, hits, history=payload.history)
        hits = attach_articles(attach_mentioned_meetings(written.text, hits))
    except Exception:
        logger.exception("chat failed")
        return 503, ChatOut(answer="", items=[], error="Chat failed. Try again.")
    return ChatOut(
        answer=written.text,
        items=[_hit_out(hit) for hit in hits],
        prompt_tokens=written.prompt_tokens,
        output_tokens=written.output_tokens,
        total_tokens=written.total_tokens,
        context_window=written.context_window,
    )


def _category_names_for_slugs(raw: str) -> list[str]:
    slugs = [part.strip() for part in (raw or "").split(",") if part.strip()]
    if not slugs:
        return []
    wanted = set(slugs)
    names: list[str] = []
    for row in Category.objects.only("name"):
        if slugify(row.name) in wanted:
            names.append(row.name)
    return names


@api.post("/documents/sync", tags=["pipeline"])
def sync_civic_documents(request):
    """Download every agenda and minutes file that is not already saved.

    Meant for the weekly timer. The download keeps running after this returns.
    A second call while the first is still going does not start another copy.
    """
    from api.civic_sync import start_civic_sync

    return start_civic_sync()


@api.get("/documents/sync", tags=["pipeline"])
def sync_civic_documents_status(request):
    """How far the latest agenda and minutes download got."""
    from api.civic_sync import civic_sync_status

    return civic_sync_status()


@api.get("/documents/{kind}/{row_id}")
def civic_document_file(request, kind: str, row_id: int):
    """The stored agenda or minutes file for an in-page preview."""
    try:
        path = civic_pdf_path(kind, row_id)
    except FileNotFoundError as exc:
        raise Http404("Document not found") from exc
    return FileResponse(path.open("rb"), content_type="application/pdf", as_attachment=False)


def _wants_documents(raw: str) -> bool:
    return (raw or "").strip().lower() in {"1", "true", "yes", "on"}


@api.get("/search", response={200: SearchOut, 503: SearchOut}, tags=["newspaper"])
def search(
    request,
    q: str = "",
    page: int = 1,
    page_size: int = 15,
    limit: int | None = None,
    categories: str = "",
    docs: str = "",
):
    """Search titled articles in Typesense (title + body)."""
    size = limit if limit is not None else page_size
    category_names = _category_names_for_slugs(categories)
    try:
        result = search_articles(
            q, size, page=page, categories=category_names or None
        )
    except TypesenseUnavailable as exc:
        return 503, SearchOut(
            items=[],
            found=0,
            error=str(exc) or "Typesense unavailable",
        )
    extras = _search_meta_by_slug([hit.slug for hit in result.items if hit.slug])
    items = [
        SearchHitOut(
            slug=hit.slug,
            title=hit.title,
            summary=hit.summary,
            category=hit.category,
            published_at=hit.published_at,
            meeting_date=(extras.get(hit.slug) or {}).get("meeting_date")
            or hit.meeting_date,
            image_url=(extras.get(hit.slug) or {}).get("image_url") or "",
        )
        for hit in result.items
    ]
    if _wants_documents(docs) and page <= 1 and (q or "").strip():
        items = [
            SearchHitOut(**row, image_url="")
            for row in search_civic_documents(q, limit=8)
        ] + items
    return SearchOut(
        items=items,
        found=result.found,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@api.get("/categories", response=list[CategoryOut], tags=["newspaper"])
def list_categories(request):
    counts = dict(
        Article.objects.exclude(title="")
        .exclude(title__isnull=True)
        .exclude(comic_q())
        .values("category__name")
        .annotate(n=Count("id"))
        .values_list("category__name", "n")
    )
    out = []
    for row in Category.objects.order_by("name"):
        n = counts.get(row.name, 0)
        if row.name == UNCATEGORIZED_NAME and n == 0:
            continue
        out.append(
            CategoryOut(
                name=row.name,
                slug=slugify(row.name),
                article_count=n,
            )
        )
    return out


@api.get("/articles", response=list[ArticleOut], tags=["newspaper"])
def list_articles(
    request,
    limit: int | None = None,
    desks: str | None = None,
    exclude_desks: str | None = None,
    category: str | None = None,
    committee: str | None = None,
    exclude_slug: str | None = None,
    kind: str = "news",
):
    """
    List articles.
    - `desks` / `exclude_desks`: homepage desk keys
    - `category` (or legacy `committee`): exact category name match (case-insensitive)
    - `exclude_slug`: omit a single article
    - `kind`: news (default, hide comics), comic, or all
    """
    qs = apply_kind_filter(_article_queryset(), kind)
    desk_q = _desk_filter(desks)
    if desk_q is not None:
        qs = qs.filter(desk_q)
    exclude_q = _desk_filter(exclude_desks)
    if exclude_q is not None:
        qs = qs.exclude(exclude_q)
    category_filter = (category or committee or "").strip()
    if category_filter:
        qs = qs.filter(category__name__iexact=category_filter)
    if exclude_slug and exclude_slug.strip():
        qs = qs.exclude(slug=exclude_slug.strip())
    if limit is not None:
        qs = qs[:limit]
    return [_serialize_article(article) for article in qs]


@api.get("/articles/pages", response=ArticlePageOut, tags=["newspaper"])
def list_article_pages(
    request,
    page: int = 1,
    page_size: int = 15,
    category: str | None = None,
    committee: str | None = None,
    kind: str = "news",
    desks: str | None = None,
    exclude_desks: str | None = None,
):
    """Paginated archive listing (newest meeting first)."""
    qs = apply_kind_filter(_article_queryset(), kind)
    desk_q = _desk_filter(desks)
    if desk_q is not None:
        qs = qs.filter(desk_q)
    exclude_q = _desk_filter(exclude_desks)
    if exclude_q is not None:
        qs = qs.exclude(exclude_q)
    category_filter = (category or committee or "").strip()
    if category_filter:
        qs = qs.filter(category__name__iexact=category_filter)
    return _paginate(qs, page, page_size)


@api.get("/articles/count", tags=["articles"])
def articles_count(request):
    """Pipeline article-count (must be registered before ``/articles/{slug}``)."""
    from api.ops.bridge import call_handler
    from api.routes.articles import get_article_count

    return call_handler(get_article_count)


@api.get("/articles/{slug}", response=ArticleDetailOut, tags=["newspaper"])
def get_article(request, slug: str):
    article = _article_queryset().filter(slug=slug).first()
    if article is None:
        raise HttpError(404, "Article not found")
    return _serialize_article_detail(article)


@api.get("/image/{art_id}", tags=["newspaper"])
def get_art_image(request, art_id: int):
    from django.conf import settings
    from django.utils.http import http_date

    from api.comics import art_is_unpublished_comic_preview

    art = Art.objects.filter(id=art_id).first()
    if art is None or not art.image_data:
        raise HttpError(404, "Image not found")
    # Unpublished comic-run preview art is only served via signed preview URLs.
    if art_is_unpublished_comic_preview(art):
        raise HttpError(404, "Image not found")

    response = HttpResponse(art.image_data, content_type="image/png")
    
    # Check if request has version parameter (cache-busting)
    version_param = request.GET.get("v")
    has_version = version_param is not None
    
    # Versioned requests: long-lived immutable cache
    # Unversioned requests (legacy/direct links): short cache with revalidation
    if has_version:
        # Cache-busting version param present: safe to cache immutably
        max_age = getattr(settings, "IMAGE_CACHE_MAX_AGE", 365 * 24 * 60 * 60)  # 1 year default
        if max_age > 0:
            response["Cache-Control"] = f"public, max-age={max_age}, immutable"
        else:
            # Dev mode: even versioned requests get short cache
            response["Cache-Control"] = "public, max-age=0, must-revalidate"
    else:
        # No version param: short cache with revalidation (legacy/direct links)
        response["Cache-Control"] = "public, max-age=300, must-revalidate"  # 5 minutes
    
    # Add Last-Modified and ETag from updated_at (for conditional requests)
    if hasattr(art, "updated_at") and art.updated_at:
        response["Last-Modified"] = http_date(art.updated_at.timestamp())
        # ETag: art_id-timestamp for uniqueness
        response["ETag"] = f'"{art.pk}-{int(art.updated_at.timestamp())}"'
    elif art.created_at:
        # Fallback to created_at if updated_at not available (migration in progress)
        response["Last-Modified"] = http_date(art.created_at.timestamp())
        response["ETag"] = f'"{art.pk}-{int(art.created_at.timestamp())}"'
    
    return response
