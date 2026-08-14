# Standard library imports
import logging
import os

# Load environment variables
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# Third-party imports
from fastapi import APIRouter, FastAPI, HTTPException, Request, Depends, status, Body
from fastapi.responses import JSONResponse, Response
import requests
from starlette.middleware.base import BaseHTTPMiddleware

# Local imports
from app.runtime import get_runtime

# Routers
from app.routers import (
    health,
    transcripts,
    articles,
    images,
    queue,
    pipeline,
    wordpress,
    journalist,
    crawler,
    editor,
    extractions,
)

# Console always; default file log stays outside /code to avoid reload churn.
_default_log_file = "/tmp/fr-mirror-app.log"
_log_file = os.environ.get("APP_LOG_PATH", _default_log_file)
_handlers = [logging.StreamHandler()]
try:
    _log_dir = os.path.dirname(_log_file)
    if _log_dir:
        os.makedirs(_log_dir, exist_ok=True)
    _handlers.append(logging.FileHandler(_log_file))
except (OSError, PermissionError):
    # Fall back to console-only logging if file logging cannot be initialized.
    pass
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=_handlers,
)
# Suppress watchfiles "change detected" spam in app logs.
logging.getLogger("watchfiles").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

# Shared services (same Postgres the newspaper reads). FastAPI HTTP is leftover.
_rt = get_runtime()
database = _rt.database
journalist_manager = _rt.journalist_manager
logger.warning(
    "FastAPI HTTP is leftover plumbing. Public pipeline and newspaper API is "
    "Django Ninja at host port DJANGO_API_PORT (default 8005) under /api/."
)

# Initialize FastAPI application
app = FastAPI(
    title="Article Generation API",
    description="API for generating articles using AI processing",
    version="1.0.0",
)

# Optional docs protection: set DOCS_SECRET in env to require ?secret=DOCS_SECRET or cookie for /docs, /redoc, /openapi.json
DOCS_PROTECTED_PATHS = ("/docs", "/redoc", "/openapi.json")
DOCS_COOKIE_NAME = "docs_secret"


class RequestLogMiddleware(BaseHTTPMiddleware):
    """Log incoming requests to /wordpress/repair-article-featured-image so we can confirm the request hits this app."""

    async def dispatch(self, request: Request, call_next):
        path = (request.scope.get("path") or "").split("?")[0]
        if (
            path.endswith("/wordpress/repair-article-featured-image")
            and request.scope.get("method") == "POST"
        ):
            logger.info(
                "REQUEST RECEIVED: POST /wordpress/repair-article-featured-image"
            )
        return await call_next(request)


class DocsProtectionMiddleware(BaseHTTPMiddleware):
    """When DOCS_SECRET is set, require secret (query or cookie) for docs and openapi."""

    async def dispatch(self, request: Request, call_next):
        path = request.scope.get("path") or ""
        if path not in DOCS_PROTECTED_PATHS:
            return await call_next(request)
        secret = (os.environ.get("DOCS_SECRET") or "").strip()
        if not secret:
            return await call_next(request)
        query_secret = request.query_params.get("secret") or ""
        cookie_secret = request.cookies.get(DOCS_COOKIE_NAME) or ""
        allowed = query_secret == secret or cookie_secret == secret
        if not allowed:
            return Response(
                content="Docs are protected. Provide ?secret=YOUR_DOCS_SECRET or set DOCS_SECRET in .env and leave unset to disable.",
                status_code=401,
                media_type="text/plain",
            )
        response = await call_next(request)
        # Set cookie when access was via query param so Swagger UI's fetch to /openapi.json succeeds
        if query_secret == secret and path in ("/docs", "/redoc"):
            response.set_cookie(
                key=DOCS_COOKIE_NAME,
                value=secret,
                max_age=3600,
                path="/",
                httponly=True,
                samesite="lax",
            )
        return response


app.add_middleware(RequestLogMiddleware)
app.add_middleware(DocsProtectionMiddleware)

logger.info("FastAPI app initialized!")

transcript_manager = _rt.transcript_manager
article_generator = _rt.article_generator
articles_db = _rt.articles_db
image_service = _rt.image_service
wordpress_sync_service = _rt.wordpress_sync_service
anchor_manager = _rt.anchor_manager
gemma_extractor = _rt.gemma_extractor
pipeline_service = _rt.pipeline_service


# ===== DEPENDENCY INJECTION (for testing override) =====


class AppDeps:
    """Container for app dependencies. Used by route handlers and overridden in tests."""

    def __init__(
        self,
        *,
        database,
        transcript_manager,
        article_generator,
        articles_db,
        journalist_manager=None,
    ):
        self.database = database
        self.transcript_manager = transcript_manager
        self.article_generator = article_generator
        self.articles_db = articles_db
        self.journalist_manager = journalist_manager


def get_app_deps(request: Request) -> AppDeps:
    """FastAPI dependency that returns app deps. Override in tests via app.dependency_overrides."""
    return request.app.state.deps


# Attach to app.state for AppDependencies
app.state.database = database
app.state.transcript_manager = transcript_manager
app.state.article_generator = article_generator
app.state.journalist_manager = journalist_manager
app.state.articles_db = articles_db
app.state.image_service = image_service
app.state.wordpress_sync_service = wordpress_sync_service
app.state.anchor_manager = anchor_manager
app.state.gemma_extractor = gemma_extractor
app.state.pipeline_service = pipeline_service

# For dependency injection (get_app_deps) used by tests
app.state.deps = AppDeps(
    database=database,
    transcript_manager=transcript_manager,
    article_generator=article_generator,
    articles_db=articles_db,
    journalist_manager=journalist_manager,
)

# Include routers
app.include_router(health.router)
app.include_router(transcripts.router)
app.include_router(articles.router)
app.include_router(images.router)
app.include_router(queue.router)
app.include_router(pipeline.router)
app.include_router(wordpress.router)
app.include_router(journalist.router)
app.include_router(crawler.router)
app.include_router(editor.router)
app.include_router(extractions.router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Log any unhandled exception so it appears in the configured log file; then return 500."""
    if isinstance(exc, HTTPException):
        raise exc
    logger.error("Unhandled exception: %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


@app.on_event("startup")
def _log_db_counts_on_startup() -> None:
    """Log transcript and article counts at startup so we can detect DB replacement or data loss."""
    db = app.state.database if hasattr(app.state, "database") else None
    if not db:
        return
    try:
        db.cursor.execute("SELECT COUNT(*) FROM transcripts")
        tc = db.cursor.fetchone()[0]
        db.cursor.execute("SELECT COUNT(*) FROM articles")
        ac = db.cursor.fetchone()[0]
        logger.info(
            "Database counts at startup: transcripts=%s, articles=%s (expected: equal; if counts dropped, DB file may have been replaced or restored).",
            tc,
            ac,
        )
    except Exception as e:
        logger.warning("Could not log startup DB counts: %s", e)
