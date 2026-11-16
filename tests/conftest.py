"""
Pytest configuration and shared fixtures for the test suite.

API tests call the Django Ninja app and patch ``api.ops.bridge.deps`` so a
request receives a test double (in-memory DB and mocks) instead of the
production runtime.
"""

import os
from unittest.mock import Mock

# Route tests use in-memory SQLite. Force this before any database open
# (open_app_database defaults to Postgres).
os.environ["APP_DB"] = "sqlite"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import pytest

from app.data.create_database import Database
from tests.api_client import django_client_with_deps


@pytest.fixture(scope="session")
def test_database():
    """
    Session-scoped in-memory SQLite database.

    Uses ``Database(":memory:")`` so no temp files are created. Shared across
    all tests that need a DB; schema is created once. Safe because tests do
    not rely on shared state in the DB.
    """
    test_db = Database(":memory:")
    yield test_db
    if test_db.is_connected:
        test_db.close()


@pytest.fixture
def mock_transcript_manager():
    """
    Mock for ``TranscriptManager`` used in the patched dependencies.

    In tests, set ``mock_transcript_manager.get_transcript.return_value = {...}``
    or ``.side_effect = Exception(...)`` to drive success or error behavior
    for transcript endpoints.
    """
    return Mock()


@pytest.fixture
def mock_article_generator():
    """
    Mock for ``ArticleGenerator`` in the patched dependencies.

    Configure in a test when an endpoint calls the article generator.
    """
    return Mock()


@pytest.fixture
def test_articles_db():
    """Mutable dict used as ``deps.articles_db`` for in-memory article helpers."""
    return {}


def _make_test_deps(test_db, mock_tm, mock_ag, articles_db):
    """
    Build a test double with the same interface as ``AppDependencies``.

    Handlers read database, transcript_manager, article_generator, articles_db,
    and so on. Other attributes (for example pipeline_service) are None so
    routes that don't use them still pass.
    """
    deps = Mock()
    deps.database = test_db
    deps.transcript_manager = mock_tm
    deps.article_generator = mock_ag
    deps.articles_db = articles_db
    deps.journalist_manager = None
    deps.pipeline_service = None
    deps.image_service = None
    return deps


@pytest.fixture
def client(test_database, mock_transcript_manager, mock_article_generator, test_articles_db):
    """Django test client with pipeline dependencies replaced by the test double."""
    deps = _make_test_deps(
        test_database,
        mock_transcript_manager,
        mock_article_generator,
        test_articles_db,
    )
    with django_client_with_deps(deps) as test_client:
        yield test_client


@pytest.fixture
def mock_transcript_data():
    """
    Sample transcript payload for unit tests (e.g. ``_cache_transcript``).

    Used by tests that need a consistent video_id, committee, and content
    without hitting the real transcript API.
    """
    return {
        "video_id": "TEST123ABC",
        "committee": "City Council",
        "title": "Test Committee Meeting",
        "content": "This is a test transcript content for testing purposes.",
        "date": "2025-09-11T20:30:00",
        "category": "grok",
    }


@pytest.fixture
def mock_article_data():
    """
    Sample article request payload for tests that call article-generation endpoints.

    Fields match the shape expected by the API (context, prompt, article_type, etc.).
    """
    return {
        "context": "Test context for article generation",
        "prompt": "Write a summary of the meeting",
        "article_type": "summary",
        "tone": "professional",
        "committee": "city_council",
    }
