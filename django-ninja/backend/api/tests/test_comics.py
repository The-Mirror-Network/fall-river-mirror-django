from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from api.comics import ComicPublishError, article_kind, comic_panels_for, comic_type, recent_anchor_lines, unique_comic_slug, _caption_html
from api.models import Anchor, Article, Transcript
from api.models.category import get_uncategorized
from app.agent_kit.agents.artists.walt_medeiros import (
    ComicDraft,
    ComicPanel,
    RatsAndChickensStrip,
)


class ComicKindTests(TestCase):
    def setUp(self):
        self.category = get_uncategorized()
        self.news = Article.objects.create(
            category=self.category,
            title="Council votes on levy",
            slug="council-votes-on-levy",
            published_at=timezone.now(),
        )
        self.comic = Article.objects.create(
            category=self.category,
            title="Levy cartoon",
            slug="levy-cartoon",
            article_type=comic_type(),
            published_at=timezone.now(),
        )

    def test_kind_labels(self):
        self.assertEqual(article_kind(self.news), "news")
        self.assertEqual(article_kind(self.comic), "comic")

    def test_list_hides_comics_by_default(self):
        response = self.client.get("/api/articles")
        slugs = [row["slug"] for row in response.json()]
        self.assertIn("council-votes-on-levy", slugs)
        self.assertNotIn("levy-cartoon", slugs)
        self.assertEqual(response.json()[0]["kind"], "news")

    def test_list_comics_only(self):
        response = self.client.get("/api/articles?kind=comic")
        body = response.json()
        self.assertEqual([row["slug"] for row in body], ["levy-cartoon"])
        self.assertEqual(body[0]["kind"], "comic")
        self.assertIn("comic_panels", body[0])

    def test_detail_still_serves_comics(self):
        response = self.client.get("/api/articles/levy-cartoon")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["kind"], "comic")

    def test_unique_slug_avoids_collision(self):
        self.assertNotEqual(unique_comic_slug("Levy cartoon"), "levy-cartoon")


class RatsAndChickensEndpointTests(TestCase):
    def setUp(self):
        self.category = get_uncategorized()
        self.news = Article.objects.create(
            category=self.category,
            title="Council votes on levy",
            slug="council-votes-on-levy",
            published_at=timezone.now(),
        )

    @patch("app.agent_kit.agents.artists.walt_medeiros.WaltMedeiros")
    def test_post_writes_this_weeks_strip(self, mock_artist_cls):
        artist = mock_artist_cls.return_value
        artist.build_strip_from_anchors.return_value = ComicDraft(
            strip=RatsAndChickensStrip(
                title="Night Hearing",
                panels=(
                    ComicPanel(
                        speaker="Skate Rat",
                        dialog="The rats tabled the sun.",
                        scene="Chickens with tiny gavels.",
                    ),
                    ComicPanel(
                        speaker="Porch Hen",
                        dialog="Aye.",
                        scene="Hen on the back steps.",
                    ),
                ),
            ),
            meta={
                "source": "anchors",
                "anchor_line_count": 1,
                "storyline": {
                    "chosen": "Night Hearing",
                    "narrative": "The rats postpone the vote.",
                    "tone": "goofy",
                    "storylines": [],
                },
            },
        )
        with patch("api.comics.recent_anchor_lines", return_value=["[08-19-2026] Budget fight"]):
            response = self.client.post(
                "/api/comics",
                data={"no_image": True},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["title"], "Rats and Chickens: Night Hearing")
        self.assertTrue(body["slug"].startswith("rats-and-chickens"))
        self.assertFalse(body["image"])
        self.assertEqual(body["comic_meta"]["source"], "anchors")
        self.assertEqual(body["comic_meta"]["storyline"]["chosen"], "Night Hearing")
        artist.build_strip_from_anchors.assert_called_once()
        artist.generate_image.assert_not_called()
        comic = Article.objects.get(pk=body["id"])
        self.assertEqual(article_kind(comic), "comic")
        self.assertEqual(comic.comic_meta["storyline"]["tone"], "goofy")
        self.assertEqual(comic.comic_meta["panels"][0]["bubble"], "speech")
        self.assertEqual(body["comic_panels"][0]["bubble"], "speech")
        self.assertEqual(body["comic_panels"][1]["dialog"], "Aye.")

    def test_comic_list_has_no_scene_writeup(self):
        Article.objects.create(
            category=self.category,
            title="Rats and Chickens: Fence",
            slug="rats-and-chickens-fence",
            article_type=comic_type(),
            bullet_points="Chicken points at a puddle by the sagging fence.",
            published_at=timezone.now(),
        )
        response = self.client.get("/api/articles?kind=comic")
        body = response.json()
        row = next(item for item in body if item["slug"] == "rats-and-chickens-fence")
        self.assertEqual(row["summary"], "")

    def test_last_panel_defaults_to_thought_balloon(self):
        comic = Article.objects.create(
            category=self.category,
            title="Rats and Chickens: Night Hearing",
            slug="rats-and-chickens-night-hearing",
            article_type=comic_type(),
            comic_meta={
                "panels": [
                    {"speaker": "Rat", "dialog": "Call the meeting.", "scene": "Yard."},
                    {"speaker": "Hen", "dialog": "It will outlast us.", "scene": "Porch."},
                ]
            },
            published_at=timezone.now(),
        )
        panels = comic_panels_for(comic)
        self.assertEqual(panels[0]["bubble"], "speech")
        self.assertEqual(panels[1]["bubble"], "thought")


class CaptionHtmlTests(TestCase):
    def test_dialog_caption_renders_speaker_lines(self):
        html = _caption_html(
            "Old Rooster: The puddle's back again.\n\nSkate Rat: I mapped a dry route."
        )
        self.assertIn('class="comic-dialog"', html)
        self.assertIn("Old Rooster:", html)
        self.assertIn("Skate Rat:", html)
        self.assertNotIn("<p>The puddle", html)

    def test_alias_still_works(self):
        with patch("api.comics.recent_anchor_lines", side_effect=ComicPublishError("No anchors")):
            response = self.client.post(
                "/api/comics/rats-and-chickens",
                data={"no_image": True},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 400)

    def test_missing_source_is_404(self):
        response = self.client.post(
            "/api/comics",
            data={"from_id": 999999, "no_image": True},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)


class RecentAnchorLinesTests(TestCase):
    def setUp(self):
        self.category = get_uncategorized()
        today = timezone.localdate()
        self.meeting_date = today.strftime("%m-%d-%Y")
        self.transcript = Transcript.objects.create(
            category=self.category,
            youtube_id="anchor-comic-test",
            meeting_date=self.meeting_date,
        )

    def test_recent_anchor_lines_formats_meeting_and_headline(self):
        Anchor.objects.create(
            transcript=self.transcript,
            run_id="run-1",
            doc_type="factual_anchor",
            anchor_headline="Parking ban debate",
            anchor_text="Council heard complaints about overnight parking.",
            text_to_embed="Parking ban debate Council heard complaints.",
            extractor_name="test",
            created_at=timezone.now(),
        )
        lines = recent_anchor_lines(days=7)
        self.assertEqual(len(lines), 1)
        self.assertIn("Parking ban debate", lines[0])
        self.assertIn(self.meeting_date, lines[0])

    def test_recent_anchor_lines_uses_latest_meeting_days_not_calendar_window(self):
        old_date = (timezone.localdate() - timedelta(days=30)).strftime("%m-%d-%Y")
        transcript = Transcript.objects.create(
            category=self.category,
            youtube_id="anchor-comic-old",
            meeting_date=old_date,
        )
        Anchor.objects.create(
            transcript=transcript,
            run_id="run-old",
            doc_type="factual_anchor",
            anchor_headline="Old but recent meeting",
            anchor_text="Still counts when no newer meetings exist.",
            text_to_embed="Old but recent meeting",
            extractor_name="test",
            created_at=timezone.now(),
        )
        lines = recent_anchor_lines(days=7)
        self.assertTrue(any("Old but recent meeting" in line for line in lines))

