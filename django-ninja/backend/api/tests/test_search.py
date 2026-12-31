from unittest.mock import patch

from django.test import SimpleTestCase

from api.typesense_articles import SearchHit, SearchPage, TypesenseUnavailable


class SearchApiTests(SimpleTestCase):
    def test_empty_query_returns_no_items(self):
        response = self.client.get("/api/search")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["items"], [])
        self.assertEqual(body["found"], 0)

    @patch(
        "api.router._search_meta_by_slug",
        return_value={
            "school-budget": {
                "meeting_date": "06-01-2024",
                "image_url": "/api/image/1",
            }
        },
    )
    @patch("api.router.search_articles")
    def test_maps_hits(self, mock_search, _mock_meta):
        mock_search.return_value = SearchPage(
            items=[
                SearchHit(
                    slug="school-budget",
                    title="School budget",
                    summary="The budget passed.",
                    category="School Committee",
                    published_at="2024-06-01T00:00:00+00:00",
                )
            ],
            found=1,
        )
        response = self.client.get("/api/search?q=budget&limit=8")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["found"], 1)
        self.assertEqual(body["items"][0]["slug"], "school-budget")
        self.assertEqual(body["items"][0]["summary"], "The budget passed.")
        self.assertEqual(body["items"][0]["meeting_date"], "06-01-2024")
        self.assertEqual(body["items"][0]["image_url"], "/api/image/1")
        mock_search.assert_called_once_with("budget", 8, page=1, categories=None)

    @patch("api.router._category_names_for_slugs", return_value=["City Council"])
    @patch("api.router.search_articles")
    def test_passes_category_filter(self, mock_search, _mock_names):
        mock_search.return_value = SearchPage()
        response = self.client.get(
            "/api/search?q=budget&categories=city-council"
        )
        self.assertEqual(response.status_code, 200)
        mock_search.assert_called_once_with(
            "budget", 15, page=1, categories=["City Council"]
        )

    @patch("api.router.search_civic_documents")
    @patch("api.router.search_articles")
    def test_docs_flag_includes_agendas_and_minutes(self, mock_search, mock_docs):
        mock_search.return_value = SearchPage()
        mock_docs.return_value = [
            {
                "kind": "minutes",
                "title": "Minutes",
                "summary": "President Cliff Ponte called the meeting to order.",
                "category": "City Council",
                "meeting_date": "2026-10-27",
                "page_number": 1,
                "slug": "",
                "published_at": "",
            }
        ]
        response = self.client.get("/api/search?q=ponte&docs=1")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["items"][0]["kind"], "minutes")
        self.assertEqual(body["items"][0]["page_number"], 1)
        mock_docs.assert_called_once_with("ponte", limit=8)

    @patch("api.router.search_articles")
    def test_typesense_down_is_503(self, mock_search):
        mock_search.side_effect = TypesenseUnavailable("connection refused")
        response = self.client.get("/api/search?q=budget")
        self.assertEqual(response.status_code, 503)
        body = response.json()
        self.assertEqual(body["items"], [])
        self.assertIn("refused", body["error"])
