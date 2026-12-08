from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from api.embeddings import EmbeddingError
from api.pipeline_publish import (
    embed_pipeline_rows,
    index_new_articles,
    publish_pipeline_content,
    reindex_all_articles,
    request_site_rebuild,
)
from api.typesense_articles import TypesenseUnavailable


class PipelinePublishTests(SimpleTestCase):
    def test_index_skips_when_no_article_ids(self):
        result = index_new_articles([])
        self.assertTrue(result.get("skipped"))
        self.assertEqual(result.get("indexed"), 0)

    @patch("api.typesense_articles.index_articles", return_value=2)
    @patch("api.models.Article.objects")
    def test_index_upserts_titled_articles(self, mock_objects, mock_index):
        qs = MagicMock()
        mock_objects.filter.return_value.exclude.return_value.exclude.return_value.select_related.return_value = (
            qs
        )
        result = index_new_articles([12, "13", None])
        self.assertEqual(result, {"success": True, "indexed": 2})
        mock_objects.filter.assert_called_once_with(pk__in=[12, 13])
        mock_index.assert_called_once_with(qs)

    @patch("api.typesense_articles.index_articles", side_effect=TypesenseUnavailable("down"))
    @patch("api.models.Article.objects")
    def test_index_does_not_raise_when_typesense_is_down(self, mock_objects, _mock_index):
        mock_objects.filter.return_value.exclude.return_value.exclude.return_value.select_related.return_value = (
            MagicMock()
        )
        result = index_new_articles([1])
        self.assertFalse(result.get("success"))
        self.assertEqual(result.get("indexed"), 0)
        self.assertIn("down", result.get("error", ""))

    @patch("api.typesense_articles.index_articles", return_value=2808)
    def test_reindex_all_articles(self, mock_index):
        result = reindex_all_articles()
        self.assertEqual(result, {"success": True, "indexed": 2808})
        mock_index.assert_called_once_with()

    def test_embed_skips_when_no_ids(self):
        result = embed_pipeline_rows()
        self.assertTrue(result.get("skipped"))
        self.assertEqual(result.get("embedded"), 0)

    @patch("api.vector_write.embed_queryset", side_effect=[1, 3, 0])
    def test_embed_scopes_to_this_run(self, mock_embed):
        result = embed_pipeline_rows(article_ids=[9], youtube_ids=["abc"])
        self.assertEqual(result["embedded"], 4)
        self.assertEqual(result["articles_embedded"], 1)
        self.assertEqual(result["anchors_embedded"], 3)
        self.assertEqual(result["chunks_embedded"], 0)
        self.assertEqual(mock_embed.call_count, 3)

    @patch("api.vector_write.embed_queryset", side_effect=EmbeddingError("no key"))
    def test_embed_does_not_raise_without_openai(self, _mock_embed):
        result = embed_pipeline_rows(article_ids=[1])
        self.assertFalse(result.get("success"))
        self.assertIn("no key", result.get("error", ""))

    def test_rebuild_skips_without_url(self):
        with patch.dict("os.environ", {"SITE_REBUILD_URL": ""}):
            result = request_site_rebuild()
        self.assertTrue(result.get("skipped"))

    @patch("urllib.request.urlopen")
    def test_rebuild_posts_webhook(self, mock_urlopen):
        response = MagicMock()
        response.status = 204
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        mock_urlopen.return_value = response
        with patch.dict("os.environ", {"SITE_REBUILD_URL": "http://rebuild.test/go"}):
            result = request_site_rebuild()
        self.assertEqual(result, {"success": True, "status": 204})
        request = mock_urlopen.call_args[0][0]
        self.assertEqual(request.full_url, "http://rebuild.test/go")
        self.assertEqual(request.get_method(), "POST")

    @patch("api.pipeline_publish.run_storyline_desk_safe", return_value={"skipped": True})
    @patch("api.pipeline_publish.request_site_rebuild", return_value={"skipped": True})
    @patch("api.pipeline_publish.reindex_all_articles", return_value={"success": True, "indexed": 2808})
    @patch("api.pipeline_publish.embed_pipeline_rows", return_value={"success": True, "embedded": 1})
    def test_publish_reindexes_then_skips_rebuild_by_default(
        self, mock_embed, mock_index, mock_rebuild, mock_desk
    ):
        result = publish_pipeline_content(article_ids=[4], youtube_ids=["vid"])
        mock_embed.assert_called_once_with(youtube_ids=["vid"], article_ids=[4])
        mock_desk.assert_called_once_with(youtube_ids=["vid"])
        mock_index.assert_called_once_with()
        mock_rebuild.assert_not_called()
        self.assertEqual(result["search_index"]["indexed"], 2808)
        self.assertTrue(result["site_rebuild"].get("skipped"))
        self.assertIn("storyline_desk", result)

    @patch("api.pipeline_publish.run_storyline_desk_safe", return_value={"skipped": True})
    @patch("api.pipeline_publish.request_site_rebuild", return_value={"success": True, "status": 204})
    @patch("api.pipeline_publish.reindex_all_articles", return_value={"success": True, "indexed": 10})
    @patch("api.pipeline_publish.embed_pipeline_rows", return_value={"success": True, "embedded": 0})
    def test_publish_rebuilds_static_when_requested(
        self, _mock_embed, _mock_index, mock_rebuild, _mock_desk
    ):
        result = publish_pipeline_content(rebuild=True)
        mock_rebuild.assert_called_once()
        self.assertEqual(result["site_rebuild"]["status"], 204)
