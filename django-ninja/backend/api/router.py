from django.db.models import Case, Count, DateField, F, Func, Prefetch, Q, Value, When
from django.http import HttpResponse
from django.utils.text import slugify
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError

from api.models import Article, Art, Category
from api.models.category import UNCATEGORIZED_NAME, category_name
from api.ops import register_ops

api = NinjaAPI(title="Fall River Mirror", version="0.1.0")
register_ops(api)


class ToDate(Func):
    """PostgreSQL to_date(text, format)."""

    function = "to_date"
    arity = 2
    output_field = DateField()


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


class ArticleDetailOut(ArticleOut):
    content: str
    journalist: str
    youtube_id: str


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


def _serialize_article(article: Article) -> ArticleOut:
    category = category_name(article)
    meeting_date = ""
    if article.transcript_id and article.transcript:
        meeting_date = (article.transcript.meeting_date or "").strip()
    return ArticleOut(
        slug=article.slug,
        title=article.title,
        summary=article.summary_for_api(),
        published_at=article.published_at.isoformat() if article.published_at else "",
        meeting_date=meeting_date,
        image_url=article.image_url_for_api(),
        section=category or article.section_label(),
        category=category,
        committee=category,
        read_minutes=article.read_minutes(),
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


@api.get("/categories", response=list[CategoryOut], tags=["newspaper"])
def list_categories(request):
    counts = dict(
        Article.objects.exclude(title="")
        .exclude(title__isnull=True)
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
):
    """
    List articles.
    - `desks` / `exclude_desks`: homepage desk keys
    - `category` (or legacy `committee`): exact category name match (case-insensitive)
    - `exclude_slug`: omit a single article
    """
    qs = _article_queryset()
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
):
    """Paginated archive listing (newest meeting first)."""
    qs = _article_queryset()
    category_filter = (category or committee or "").strip()
    if category_filter:
        qs = qs.filter(category__name__iexact=category_filter)
    return _paginate(qs, page, page_size)


@api.get("/articles/count", tags=["articles"])
def articles_count(request):
    """Pipeline article-count (must be registered before ``/articles/{slug}``)."""
    from api.ops.bridge import call_handler
    from app.routers.articles import get_article_count

    return call_handler(get_article_count)


@api.get("/articles/{slug}", response=ArticleDetailOut, tags=["newspaper"])
def get_article(request, slug: str):
    article = _article_queryset().filter(slug=slug).first()
    if article is None:
        raise HttpError(404, "Article not found")
    return _serialize_article_detail(article)


@api.get("/image/{art_id}", tags=["newspaper"])
def get_art_image(request, art_id: int):
    art = Art.objects.filter(id=art_id).first()
    if art is None or not art.image_data:
        raise HttpError(404, "Image not found")
    return HttpResponse(art.image_data, content_type="image/png")
