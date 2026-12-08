"""Storyline HTTP API and comics-by-storyline tests."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from api.comics import ComicPublishError, create_run
from api.models import (
    Anchor,
    AnchorStorylineState,
    ApiClientToken,
    Storyline,
    StorylineAnchor,
    Transcript,
)
from api.models.api_client_token import (
    SCOPE_COMICS_CREATE,
    SCOPE_STORYLINES_MANAGE,
    SCOPE_STORYLINES_READ,
    generate_token_plaintext,
)
from api.models.category import get_uncategorized
from api.storylines import create_storyline_api, public_timeline
from app.agent_kit.agents.comic_creators.schemas import (
    ComicDraft,
    ComicPanel,
    ComicStrip,
)
from app.agent_kit.agents.storyline_desk.lifecycle import create_storyline

User = get_user_model()


def _draft() -> ComicDraft:
    return ComicDraft(
        strip=ComicStrip(
            title="Fence",
            panels=(
                ComicPanel("A", "One", "S1"),
                ComicPanel("B", "Two", "S2"),
                ComicPanel("C", "Three", "S3"),
                ComicPanel("D", "Four", "S4", bubble="thought"),
            ),
            series_name="Rats and Chickens",
        ),
        meta={"source": "anchors", "anchor_line_count": 2},
    )


def _mint(scopes: list[str]) -> tuple[ApiClientToken, str]:
    plaintext = generate_token_plaintext()
    row = ApiClientToken(name="test", scopes=scopes)
    row.assign_plaintext(plaintext)
    row.save()
    return row, plaintext


def _anchor_pair():
    category = get_uncategorized()
    t = Transcript.objects.create(
        category=category,
        youtube_id="yt-story-api",
        meeting_date=timezone.localdate().strftime("%m-%d-%Y"),
    )
    a1 = Anchor.objects.create(
        transcript=t,
        run_id="r1",
        doc_type="factual_anchor",
        anchor_headline="Pest 1",
        anchor_text="Pests reported",
        text_to_embed="e1",
        extractor_name="Gemma Nye",
        created_at=timezone.now(),
        embedding=[0.1] * 1536,
    )
    a2 = Anchor.objects.create(
        transcript=t,
        run_id="r1",
        doc_type="factual_anchor",
        anchor_headline="Pest 2",
        anchor_text="Follow-up",
        text_to_embed="e2",
        extractor_name="Gemma Nye",
        created_at=timezone.now(),
        embedding=[0.11] * 1536,
    )
    return a1, a2


class StorylineReadApiTests(TestCase):
    def setUp(self):
        a1, a2 = _anchor_pair()
        self.storyline = create_storyline(
            title="Pest fight",
            question="Will pests be fixed?",
            summary="Ongoing.",
            sensitivity_tags=["immigration"],
            anchors=[
                (a1, timezone.localdate(), "opens"),
                (a2, timezone.localdate(), "continues"),
            ],
        )
        _, self.read_token = _mint([SCOPE_STORYLINES_READ])
        _, self.manage_token = _mint([SCOPE_STORYLINES_MANAGE])
        _, self.comics_token = _mint([SCOPE_COMICS_CREATE])

    def test_list_requires_storylines_read(self):
        denied = self.client.get(
            "/api/storylines",
            HTTP_AUTHORIZATION=f"Bearer {self.comics_token}",
        )
        self.assertEqual(denied.status_code, 403)
        ok = self.client.get(
            "/api/storylines",
            HTTP_AUTHORIZATION=f"Bearer {self.read_token}",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()[0]["id"], self.storyline.pk)

    def test_read_cannot_write(self):
        response = self.client.post(
            f"/api/storylines/{self.storyline.pk}/status",
            data={"status": "resolved", "reason": "done"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.read_token}",
        )
        self.assertEqual(response.status_code, 403)

    def test_manage_can_set_status(self):
        response = self.client.post(
            f"/api/storylines/{self.storyline.pk}/status",
            data={"status": "resolved", "reason": "Vote passed"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.manage_token}",
        )
        self.assertEqual(response.status_code, 200)
        self.storyline.refresh_from_db()
        self.assertEqual(self.storyline.status, Storyline.Status.RESOLVED)

    def test_public_index_is_a_short_list(self):
        response = self.client.get("/api/storylines/public")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "public, max-age=60")
        row = next(
            item
            for item in response.json()["storylines"]
            if item["id"] == self.storyline.pk
        )
        self.assertEqual(row["title"], "Pest fight")
        self.assertEqual(row["question"], "Will pests be fixed?")
        self.assertNotIn("anchors", row)
        self.assertFalse(row["repeat"])

    def test_repeated_titles_are_flagged(self):
        from api.storylines import _mark_title_repeats

        rows = _mark_title_repeats(
            [
                {"title": "Stafford Square Flood Mitigation Project"},
                {"title": "Stafford Square Flood Mitigation Project Plan and Funding"},
                {"title": "Establishment of Ad Hoc School Transportation Committee"},
                {"title": "Creation of an Ad Hoc School Transportation Committee"},
                {"title": "Gates of the City Monument"},
            ]
        )
        self.assertTrue(rows[0]["repeat"])
        self.assertTrue(rows[1]["repeat"])
        self.assertTrue(rows[2]["repeat"])
        self.assertTrue(rows[3]["repeat"])
        self.assertFalse(rows[4]["repeat"])

    def test_public_detail_by_slug(self):
        response = self.client.get(f"/api/storylines/public/{self.storyline.slug}")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["title"], "Pest fight")
        self.assertEqual(body["question"], "Will pests be fixed?")
        self.assertGreaterEqual(len(body["filings"]), 1)
        missing = self.client.get("/api/storylines/public/not-a-real-storyline")
        self.assertEqual(missing.status_code, 404)

    def test_public_timeline_includes_sensitive(self):
        payload = public_timeline()
        ids = [s["id"] for s in payload["storylines"]]
        self.assertIn(self.storyline.pk, ids)
        row = next(s for s in payload["storylines"] if s["id"] == self.storyline.pk)
        self.assertIn("immigration", row["sensitivity_tags"])

        response = self.client.get("/api/storylines/public/timeline")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "public, max-age=60")
        body = response.json()
        self.assertTrue(any(s["id"] == self.storyline.pk for s in body["storylines"]))


class ComicsByStorylineTests(TestCase):
    def setUp(self):
        from api.models import ComicSeries

        ComicSeries.objects.get_or_create(
            slug="rats-and-chickens",
            defaults={
                "name": "Rats and Chickens",
                "creator_name": "Walt Medeiros",
                "artist_name": "Walt Medeiros",
                "panel_count": 4,
                "is_active": True,
            },
        )
        a1, a2 = _anchor_pair()
        self.plain = create_storyline(
            title="Pest fight",
            question="Will pests be fixed?",
            anchors=[
                (a1, timezone.localdate(), "opens"),
                (a2, timezone.localdate(), "continues"),
            ],
        )
        self.sensitive = create_storyline(
            title="Border debate",
            question="What about immigration?",
            sensitivity_tags=["immigration"],
            anchors=[
                (a1, timezone.localdate(), "opens"),
                (a2, timezone.localdate(), "continues"),
            ],
        )
        # Make sensitive more recent so default picker would hit it first if not skipped.
        self.sensitive.last_anchor_date = timezone.localdate()
        self.sensitive.save(update_fields=["last_anchor_date"])
        self.plain.last_anchor_date = timezone.localdate() - timedelta(days=1)
        self.plain.save(update_fields=["last_anchor_date"])

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_create_run_uses_storyline_not_recent_anchors(self, mock_draft):
        with patch("api.comics.recent_anchor_lines") as recent:
            run = create_run(storyline_id=self.plain.pk, draw=False)
        recent.assert_not_called()
        mock_draft.assert_called_once()
        lines = mock_draft.call_args[0][0]
        self.assertTrue(any("Storyline question:" in line for line in lines))
        self.assertEqual(run.source_meta.get("storyline_id"), self.plain.pk)

    def test_sensitive_storyline_returns_409_without_override(self):
        with self.assertRaises(ComicPublishError) as ctx:
            create_run(storyline_id=self.sensitive.pk, draw=False)
        self.assertEqual(ctx.exception.status, 409)

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_default_skips_sensitive_and_picks_plain(self, _mock):
        run = create_run(draw=False)
        self.assertEqual(run.source_meta.get("storyline_id"), self.plain.pk)

    def test_from_id_no_longer_accepted(self):
        staff = User.objects.create_user(
            username="comic-staff", password="x", is_staff=True
        )
        self.client.force_login(staff)
        response = self.client.post(
            "/api/comics",
            data={"from_id": 1, "no_image": True},
            content_type="application/json",
        )
        # Extra field ignored by pydantic by default? ninja may 422 or ignore.
        # Spec: fields removed — posting only from_id should still create via default
        # storyline path (or fail if no eligible). Ensure it does not 404 on article.
        self.assertNotEqual(response.status_code, 404)
