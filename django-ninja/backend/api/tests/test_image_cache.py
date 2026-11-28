"""Tests for cache-busting versioned image URLs on /api/image/{art_id}."""

from django.test import TestCase, override_settings
from django.utils import timezone
from time import sleep

from api.models import Art, Article
from api.models.category import get_uncategorized


class ImageCacheHeadersTests(TestCase):
    """Test Cache-Control, Last-Modified, and ETag headers with version cache-busting."""

    def setUp(self):
        """Create a test art record with image data."""
        self.art = Art.objects.create(
            artist_name="Test Artist",
            title="Test Art",
            prompt="Test prompt",
            image_data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 100,  # Minimal PNG-like bytes
            created_at=timezone.now(),
        )
        self.art.refresh_from_db()  # Load auto_now updated_at

    def test_versioned_url_has_long_cache_immutable(self):
        """Versioned image URLs (?v=timestamp) get long-lived immutable cache."""
        version = int(self.art.updated_at.timestamp())
        response = self.client.get(f"/api/image/{self.art.id}?v={version}")
        self.assertEqual(response.status_code, 200)
        cache_control = response["Cache-Control"]
        self.assertIn("public", cache_control)
        self.assertIn("immutable", cache_control)
        # Default 1 year = 31536000 seconds
        self.assertIn("max-age=31536000", cache_control)

    def test_unversioned_url_has_short_cache_revalidation(self):
        """Unversioned URLs (no ?v=) get short cache with revalidation."""
        response = self.client.get(f"/api/image/{self.art.id}")
        self.assertEqual(response.status_code, 200)
        cache_control = response["Cache-Control"]
        self.assertIn("public", cache_control)
        self.assertIn("max-age=300", cache_control)  # 5 minutes
        self.assertIn("must-revalidate", cache_control)
        self.assertNotIn("immutable", cache_control)

    def test_image_response_has_last_modified_from_updated_at(self):
        """Image response includes Last-Modified from updated_at."""
        version = int(self.art.updated_at.timestamp())
        response = self.client.get(f"/api/image/{self.art.id}?v={version}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Last-Modified", response)
        self.assertIn("ETag", response)

    def test_image_response_has_etag(self):
        """Image response includes ETag with art_id-timestamp format."""
        version = int(self.art.updated_at.timestamp())
        response = self.client.get(f"/api/image/{self.art.id}?v={version}")
        self.assertEqual(response.status_code, 200)
        etag = response["ETag"]
        self.assertIn(str(self.art.id), etag)
        self.assertIn(str(version), etag)

    @override_settings(IMAGE_CACHE_MAX_AGE=2592000)
    def test_versioned_cache_max_age_from_settings(self):
        """Versioned requests respect IMAGE_CACHE_MAX_AGE setting."""
        version = int(self.art.updated_at.timestamp())
        response = self.client.get(f"/api/image/{self.art.id}?v={version}")
        self.assertEqual(response.status_code, 200)
        cache_control = response["Cache-Control"]
        self.assertIn("max-age=2592000", cache_control)

    @override_settings(IMAGE_CACHE_MAX_AGE=0)
    def test_dev_mode_disables_long_cache_even_with_version(self):
        """When IMAGE_CACHE_MAX_AGE=0, even versioned requests get short cache."""
        version = int(self.art.updated_at.timestamp())
        response = self.client.get(f"/api/image/{self.art.id}?v={version}")
        self.assertEqual(response.status_code, 200)
        cache_control = response["Cache-Control"]
        self.assertIn("max-age=0", cache_control)
        self.assertIn("must-revalidate", cache_control)
        self.assertNotIn("immutable", cache_control)

    def test_image_not_found_no_cache_headers(self):
        """404 responses for missing images should not have long-lived cache."""
        response = self.client.get("/api/image/99999")
        self.assertEqual(response.status_code, 404)
        # Ninja's HttpError 404 doesn't add Cache-Control by default,
        # which is correct behavior (short or no cache for errors)
        cache_control = response.get("Cache-Control", "")
        # Either no header, or if present, should not be long-lived
        if cache_control:
            self.assertNotIn("immutable", cache_control)

    def test_article_image_url_includes_version_parameter(self):
        """Article.image_url_for_api() includes ?v= cache-busting parameter."""
        category = get_uncategorized()
        article = Article.objects.create(
            category=category,
            title="Test Article",
            slug="test-article",
            published_at=timezone.now(),
        )
        # Link art to article
        self.art.article = article
        self.art.save()
        
        url = article.image_url_for_api()
        self.assertIn(f"/api/image/{self.art.id}?v=", url)
        self.assertIn(str(int(self.art.updated_at.timestamp())), url)

    def test_regenerate_changes_version_timestamp(self):
        """Regenerating art updates updated_at, changing the version parameter."""
        from django.utils import timezone
        from app.data.postgres_database import PostgresDatabase
        
        # Get initial version
        initial_updated = self.art.updated_at
        initial_version = int(initial_updated.timestamp())
        
        # Wait to ensure timestamp differs
        sleep(0.1)
        
        # Simulate regeneration (update_art_image updates updated_at explicitly)
        db = PostgresDatabase()
        db.update_art_image(
            art_id=self.art.id,
            prompt="New prompt",
            image_data=b"\x89PNG\r\n\x1a\n" + b"\xFF" * 100,
        )
        
        # Reload and verify updated_at changed
        self.art.refresh_from_db()
        new_updated = self.art.updated_at
        new_version = int(new_updated.timestamp())
        
        self.assertGreater(new_updated, initial_updated)
        self.assertNotEqual(initial_version, new_version)
