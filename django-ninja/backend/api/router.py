from ninja import NinjaAPI, Schema

from api.models import Article

api = NinjaAPI(title="Fall River Mirror", version="0.1.0")


class ArticleOut(Schema):
    slug: str
    title: str
    summary: str
    published_at: str


@api.get("/health")
def health(request):
    return {"status": "ok", "stack": "django-ninja"}


@api.get("/articles", response=list[ArticleOut])
def list_articles(request):
    articles = (
        Article.objects.exclude(title="")
        .exclude(title__isnull=True)
        .order_by("-published_at", "-id")
    )
    return [
        ArticleOut(
            slug=article.slug,
            title=article.title,
            summary=article.summary_for_api(),
            published_at=article.published_at.isoformat() if article.published_at else "",
        )
        for article in articles
    ]
