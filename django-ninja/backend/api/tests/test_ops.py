from django.test import SimpleTestCase


class PipelineOpsStubTests(SimpleTestCase):
    def test_wordpress_routes_are_absent(self):
        response = self.client.get("/api/wordpress/test-jwt")
        self.assertEqual(response.status_code, 404)

    def test_health_mentions_in_process_pipeline(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body.get("stack"), "django-ninja")
        self.assertEqual(body.get("pipeline"), "in-process")

    def test_openapi_keeps_domain_tags(self):
        spec = self.client.get("/api/openapi.json")
        self.assertEqual(spec.status_code, 200)
        tags = set()
        for operations in spec.json().get("paths", {}).values():
            for operation in operations.values():
                if isinstance(operation, dict):
                    tags.update(operation.get("tags") or [])
        for name in (
            "newspaper",
            "pipeline",
            "queue",
            "transcripts",
            "articles",
            "images",
            "extractions",
            "editor",
            "crawler",
            "journalist",
        ):
            self.assertIn(name, tags)
