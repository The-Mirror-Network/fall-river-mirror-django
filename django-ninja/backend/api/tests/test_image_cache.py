"""Tests for image cache headers on /api/image/{art_id}."""

from django.test import TestCase, override_settings
from django.utils import timezone

from api.models import Art


class ImageCacheHeadersTests(TestCase):
    """Test Cache-Control and Last-Modified headers on art image responses."""

    def setUp(self):
        """Create a test art record with image data."""
        self.art = Art.objects.create(
            artist_name="Test Artist",
            title="Test Art",
            prompt="Test prompt",
            image_data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 100,  # Minimal PNG-like bytes
            created_at=timezone.now(),
        )

    def test_image_response_has_cache_control_header(self):
        """Successful image response includes Cache-Control header."""
        response = self.client.get(f"/api/image/{self.art.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Cache-Control", response)
        cache_control = response["Cache-Control"]
        self.assertIn("public", cache_control)
        self.assertIn("max-age=", cache_control)
        self.assertIn("immutable", cache_control)

    def test_image_response_has_last_modified_header(self):
        """Successful image response includes Last-Modified header when art has created_at."""
        response = self.client.get(f"/api/image/{self.art.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Last-Modified", response)

    @override_settings(IMAGE_CACHE_MAX_AGE=2592000)
    def test_image_cache_max_age_from_settings(self):
        """Cache-Control max-age respects IMAGE_CACHE_MAX_AGE setting."""
        response = self.client.get(f"/api/image/{self.art.id}")
        self.assertEqual(response.status_code, 200)
        cache_control = response["Cache-Control"]
        self.assertIn("max-age=2592000", cache_control)

    @override_settings(IMAGE_CACHE_MAX_AGE=0)
    def test_image_cache_zero_max_age_uses_revalidation(self):
        """When IMAGE_CACHE_MAX_AGE=0, uses max-age=0 with must-revalidate."""
        response = self.client.get(f"/api/image/{self.art.id}")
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

    def test_art_without_created_at_still_works(self):
        """Art without created_at still serves image with cache headers."""
        art_no_date = Art.objects.create(
            artist_name="Test Artist 2",
            title="Test Art 2",
            image_data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 100,
            created_at=None,
        )
        response = self.client.get(f"/api/image/{art_no_date.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Cache-Control", response)
        # Last-Modified should not be present without created_at
        self.assertNotIn("Last-Modified", response)
