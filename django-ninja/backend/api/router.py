from django.db.models import Case, DateField, F, Func, Prefetch, Q, Value, When
from django.http import HttpResponse
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError

from api.models import Article, Art

api = NinjaAPI(title="Fall River Mirror", version="0.1.0")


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
    committee: str
    read_minutes: int


class ArticleDetailOut(ArticleOut):
    content: str
    journalist: str
    youtube_id: str


# Homepage desks (committee name variants).
DESK_FILTERS = {
    "city_council": Q(committee__icontains="City Council"),
    "school": (
        Q(committee__icontains="School Committee")
        | Q(committee__icontains="School Department")
    ),
    "historical": (
        Q(committee__icontains="Historical Commission")
        | Q(committee__icontains="Historic District Commission")
        | Q(committee__icontains="Historical District Commission")
    ),
    "public_safety": Q(committee__icontains="Public Safety"),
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
        .select_related("article_type", "journalist", "transcript")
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
    committee = article.committee or ""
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
        section=committee or article.section_label(),
        committee=committee,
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
        committee=base.committee,
        read_minutes=base.read_minutes,
        content=article.content or "",
        journalist=article.journalist.full_name if article.journalist_id else "",
        youtube_id=(article.youtube_id or "").strip(),
    )


@api.get("/health")
def health(request):
    return {"status": "ok", "stack": "django-ninja"}


@api.get("/articles", response=list[ArticleOut])
def list_articles(
    request,
    limit: int | None = None,
    desks: str | None = None,
    exclude_desks: str | None = None,
    committee: str | None = None,
    exclude_slug: str | None = None,
):
    """
    List articles.
    - `desks`: include only these desks (`city_council`, `school`, `historical`, `public_safety`)
    - `exclude_desks`: omit these desks (same keys)
    - `committee`: exact committee name match (case-insensitive)
    - `exclude_slug`: omit a single article (e.g. current page)
    """
    qs = _article_queryset()
    desk_q = _desk_filter(desks)
    if desk_q is not None:
        qs = qs.filter(desk_q)
    exclude_q = _desk_filter(exclude_desks)
    if exclude_q is not None:
        qs = qs.exclude(exclude_q)
    if committee and committee.strip():
        qs = qs.filter(committee__iexact=committee.strip())
    if exclude_slug and exclude_slug.strip():
        qs = qs.exclude(slug=exclude_slug.strip())
    if limit is not None:
        qs = qs[:limit]
    return [_serialize_article(article) for article in qs]


@api.get("/articles/{slug}", response=ArticleDetailOut)
def get_article(request, slug: str):
    article = _article_queryset().filter(slug=slug).first()
    if article is None:
        raise HttpError(404, "Article not found")
    return _serialize_article_detail(article)


@api.get("/image/{art_id}")
def get_art_image(request, art_id: int):
    art = Art.objects.filter(id=art_id).first()
    if art is None or not art.image_data:
        raise HttpError(404, "Image not found")
    return HttpResponse(art.image_data, content_type="image/png")
