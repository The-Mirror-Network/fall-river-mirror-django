import json
from unittest import TestCase

from api.chunking import chunk_plain_text, chunk_transcript_content
from api.models.article import Article
from api.retrieve import RetrieveHit, answer_from_hits, unique_article_links


class ArticleEmbedTextTests(TestCase):
    def test_strips_html_and_joins_title_bullets_body(self):
        article = Article(
            title=" School budget ",
            bullet_points="<li>Raise levy</li>",
            content="<p>Council  voted.</p>",
        )
        self.assertEqual(
            article.text_to_embed(),
            "School budget\n\nRaise levy\n\nCouncil voted.",
        )


class TranscriptChunkingTests(TestCase):
    def test_youtube_snippets_keep_timestamps(self):
        payload = {
            "snippets": [
                {"text": "The clerk called the roll.", "start": 12.0, "duration": 4.0},
                {"text": "All members were present.", "start": 16.0, "duration": 3.0},
            ]
        }
        chunks = chunk_transcript_content(json.dumps(payload))
        self.assertEqual(len(chunks), 1)
        self.assertIn("clerk called the roll", chunks[0].text)
        self.assertEqual(chunks[0].start_seconds, 12.0)
        self.assertEqual(chunks[0].end_seconds, 19.0)

    def test_plain_text_splits_long_blocks(self):
        text = " ".join(["ordinance"] * 600)
        chunks = chunk_plain_text(text, target=80, overlap=10)
        self.assertGreater(len(chunks), 1)
        self.assertEqual(chunks[0].chunk_index, 0)
        self.assertTrue(all(chunk.text for chunk in chunks))

    def test_empty_content_is_empty(self):
        self.assertEqual(chunk_transcript_content(""), [])
        self.assertEqual(chunk_plain_text("   "), [])


class AnswerFromHitsTests(TestCase):
    def test_empty_hits_explain_gap(self):
        text = answer_from_hits("tax rate", [])
        self.assertIn("Nothing in the meeting records", text)
        self.assertNotIn("anchor", text.lower())

    def test_prose_links_timestamp_without_source_labels(self):
        hits = [
            RetrieveHit(
                source="anchors",
                text="Council deferred the tax rate.",
                citation="Tax rate · 1:02:03",
                score=0.9,
                meeting_date="03-15-2026",
                committee="City Council",
                row_id=1,
                youtube_id="abcDEF12345",
                timestamp="1:02:03",
                timestamp_seconds=3723,
            )
        ]
        text = answer_from_hits("tax rate", hits)
        self.assertNotIn("anchors", text.lower())
        self.assertIn("City Council", text)
        self.assertIn("deferred the tax rate", text)
        self.assertIn("t=3723s", text)
        self.assertIn("[1:02:03]", text)

    def test_unique_article_links_dedupe_by_slug(self):
        hits = [
            RetrieveHit(
                source="anchors",
                text="Council deferred the tax rate.",
                citation="",
                score=0.9,
                meeting_date="03-15-2026",
                committee="City Council",
                row_id=1,
                youtube_id="abcDEF12345",
                article_slug="council-deferred-tax-rate",
                article_title="Council deferred the tax rate",
            ),
            RetrieveHit(
                source="anchors",
                text="A later remark.",
                citation="",
                score=0.8,
                meeting_date="03-15-2026",
                committee="City Council",
                row_id=2,
                youtube_id="abcDEF12345",
                article_slug="council-deferred-tax-rate",
                article_title="Council deferred the tax rate",
            ),
        ]
        self.assertEqual(
            unique_article_links(hits),
            [("council-deferred-tax-rate", "Council deferred the tax rate")],
        )
