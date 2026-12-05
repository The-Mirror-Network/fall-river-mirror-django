from django.test import SimpleTestCase


class PipelineOpsStubTests(SimpleTestCase):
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
            "rag",
            "comics",
            "auth",
            "pipeline-debug-logs",
        ):
            self.assertIn(name, tags)

    def test_create_comic_openapi_example(self):
        spec = self.client.get("/api/openapi.json").json()
        create = spec["paths"]["/api/comics"]["post"]
        schema_ref = create["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        schema_name = schema_ref.rsplit("/", 1)[-1]
        example = spec["components"]["schemas"][schema_name].get("example")
        self.assertEqual(example.get("no_image"), False)

    def test_retrieve_openapi_example_uses_pickleball_defaults(self):
        spec = self.client.get("/api/openapi.json").json()
        retrieve = spec["paths"]["/api/retrieve"]["post"]
        schema_ref = retrieve["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        schema_name = schema_ref.rsplit("/", 1)[-1]
        example = spec["components"]["schemas"][schema_name].get("example")
        self.assertEqual(example.get("q"), "pickleball courts")
        self.assertEqual(example.get("sources"), ["anchors", "articles"])
        self.assertEqual(example.get("k"), 8)
