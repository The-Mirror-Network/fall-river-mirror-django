from ninja import Router

from api.ops.bridge import wordpress_gone

router = Router(tags=["wordpress"])


@router.get("/wordpress/{path:path}")
def wordpress_get(request, path: str):
    wordpress_gone()


@router.post("/wordpress/{path:path}")
def wordpress_post(request, path: str):
    wordpress_gone()


@router.post("/sync-article-to-wordpress/{article_id}")
def sync_article_wp(request, article_id: int):
    wordpress_gone()


@router.post("/sync-articles-to-wordpress")
def sync_articles_wp(request):
    wordpress_gone()


@router.post("/sync-missing-articles-to-wordpress")
def sync_missing_wp(request):
    wordpress_gone()
