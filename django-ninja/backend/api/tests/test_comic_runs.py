"""Comic run HITL status machine, auth, preview, and image-leak tests."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from api.comics import (
    ComicPublishError,
    approve_and_publish,
    approve_run,
    art_is_unpublished_comic_preview,
    comic_panels_for,
    comic_type,
    create_run,
    draw_run,
    issue_preview_token,
    publish_run,
    reject_run,
    request_changes_run,
    revise_run,
)
from api.models import Art, Article, ComicRun, ComicRunPanel, ComicSeries
from api.models.category import get_uncategorized
from app.agent_kit.agents.comic_creators.schemas import (
    ComicDraft,
    ComicPanel,
    ComicStrip,
    StorylinePlan,
)

User = get_user_model()


def _draft() -> ComicDraft:
    return ComicDraft(
        strip=ComicStrip(
            title="Fence Line",
            panels=(
                ComicPanel("A", "One", "Scene one"),
                ComicPanel("B", "Two", "Scene two"),
                ComicPanel("C", "Three", "Scene three"),
                ComicPanel("D", "Four", "Scene four", bubble="thought"),
            ),
            series_name="Rats and Chickens",
        ),
        meta={
            "source": "anchors",
            "anchor_line_count": 2,
            "storyline": StorylinePlan(
                chosen="Fence", narrative="A fence dispute.", tone="goofy"
            ).to_dict(),
        },
    )


def _fake_draw(strip, index, *, image_model=None):
    return {
        "image_url": "data:image/png;base64,aGVsbG8=",
        "prompt_used": f"panel {index}",
        "artist": "Walt Medeiros",
        "medium": "watercolor",
        "aesthetic": "sunday_strip",
        "model": image_model or "gpt-image-2.6-flare",
    }


class ComicRunLifecycleTests(TestCase):
    def setUp(self):
        self.category = get_uncategorized()
        self.series, _ = ComicSeries.objects.get_or_create(
            slug="rats-and-chickens",
            defaults={
                "name": "Rats and Chickens",
                "creator_name": "Walt Medeiros",
                "artist_name": "Walt Medeiros",
                "panel_count": 4,
                "is_active": True,
            },
        )
        self.staff = User.objects.create_user(
            username="run-staff", password="x", is_staff=True
        )

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_create_run_no_draw_stays_draft_no_article(self, _mock):
        with patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            run = create_run(draw=False)
        self.assertEqual(run.status, ComicRun.Status.DRAFT)
        self.assertFalse(Article.objects.filter(article_type=comic_type()).exists())
        response = self.client.get("/api/articles?kind=comic")
        self.assertEqual(response.json(), [])

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draw_panel",
        side_effect=_fake_draw,
    )
    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_draw_moves_to_in_review(self, _draft_mock, _draw_mock):
        with patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            run = create_run(draw=True)
        self.assertEqual(run.status, ComicRun.Status.IN_REVIEW)
        self.assertEqual(run.panels.filter(is_selected=True).count(), 4)
        art = run.panels.filter(is_selected=True).first().art
        self.assertEqual(art.model, "gpt-image-2.6-flare")
        self.assertIsNone(art.article_id)

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draw_panel",
        side_effect=_fake_draw,
    )
    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_approve_publish_creates_article(self, _d, _draw):
        with patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            run = create_run(draw=True)
        run = approve_run(run.pk, user=self.staff)
        self.assertEqual(run.status, ComicRun.Status.APPROVED)
        self.assertIsNotNone(run.approved_at)
        self.assertEqual(run.approved_by_id, self.staff.pk)
        result = publish_run(run.pk)
        self.assertEqual(result["status"], ComicRun.Status.PUBLISHED)
        comic = Article.objects.get(pk=result["id"])
        self.assertEqual(comic.comic_meta["series"], "rats-and-chickens")
        self.assertEqual(comic.comic_meta["run_id"], run.pk)
        panels = comic_panels_for(comic)
        self.assertEqual(len(panels), 4)
        self.assertTrue(all(p["image_url"] for p in panels))

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draw_panel",
        side_effect=_fake_draw,
    )
    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_approve_and_publish_combined(self, _d, _draw):
        with patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            run = create_run(draw=True)
        result = approve_and_publish(run.pk, user=self.staff)
        run.refresh_from_db()
        self.assertEqual(run.status, ComicRun.Status.PUBLISHED)
        self.assertIsNotNone(run.approved_at)
        self.assertEqual(Article.objects.filter(pk=result["id"]).count(), 1)

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draw_panel",
        side_effect=_fake_draw,
    )
    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_reject_and_request_changes(self, _d, _draw):
        with patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            run = create_run(draw=True)
        rejected = reject_run(run.pk, reason="nope", user=self.staff)
        self.assertEqual(rejected.status, ComicRun.Status.REJECTED)

        with patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            run2 = create_run(draw=True)
        changed = request_changes_run(run2.pk, feedback="fix panel 2", user=self.staff)
        self.assertEqual(changed.status, ComicRun.Status.DRAFT)

    def test_invalid_transitions_409(self):
        run = ComicRun.objects.create(
            series=self.series,
            status=ComicRun.Status.DRAFT,
            script={"title": "X", "panels": []},
        )
        with self.assertRaises(ComicPublishError) as ctx:
            publish_run(run.pk)
        self.assertEqual(ctx.exception.status, 409)
        with self.assertRaises(ComicPublishError) as ctx:
            approve_run(run.pk)
        self.assertEqual(ctx.exception.status, 409)

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.revise_script",
        return_value=_draft().strip,
    )
    def test_cannot_revise_published(self, _rev):
        run = ComicRun.objects.create(
            series=self.series,
            status=ComicRun.Status.PUBLISHED,
            script={"title": "X", "panels": [{"speaker": "A", "dialog": "b", "scene": "c"}]},
        )
        with self.assertRaises(ComicPublishError) as ctx:
            revise_run(run.pk, "change it")
        self.assertEqual(ctx.exception.status, 409)

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draw_panel"
    )
    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_partial_draw_failure_stays_draft(self, _d, mock_draw):
        def fail_on_third(strip, index, *, image_model=None):
            if index == 2:
                return {"image_url": None, "error": "boom", "model": "gpt-image-2.6-flare"}
            return _fake_draw(strip, index, image_model=image_model)

        mock_draw.side_effect = fail_on_third
        with patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            with self.assertRaises(ComicPublishError):
                create_run(draw=True)
        run = ComicRun.objects.latest("id")
        self.assertEqual(run.status, ComicRun.Status.DRAFT)
        self.assertIn("boom", run.error)
        self.assertFalse(Article.objects.filter(article_type=comic_type()).exists())


class ComicPreviewAndLeakTests(TestCase):
    def setUp(self):
        self.series, _ = ComicSeries.objects.get_or_create(
            slug="rats-and-chickens",
            defaults={
                "name": "Rats and Chickens",
                "creator_name": "Walt Medeiros",
                "artist_name": "Walt Medeiros",
                "panel_count": 4,
                "is_active": True,
            },
        )
        self.staff = User.objects.create_user(
            username="prev-staff", password="x", is_staff=True
        )
        self.run = ComicRun.objects.create(
            series=self.series,
            status=ComicRun.Status.IN_REVIEW,
            script={
                "title": "Preview",
                "panels": [
                    {"speaker": "A", "dialog": "Hi", "scene": "Yard", "bubble": "speech"}
                ],
            },
        )
        self.art = Art.objects.create(
            artist_name="Walt Medeiros",
            title="panel",
            image_data=b"png-bytes",
            model="gpt-image-1",
            created_at=timezone.now(),
        )
        ComicRunPanel.objects.create(
            run=self.run, panel_index=0, revision=0, art=self.art, is_selected=True
        )

    def test_public_image_404_for_unpublished_run_art(self):
        self.assertTrue(art_is_unpublished_comic_preview(self.art))
        response = self.client.get(f"/api/image/{self.art.pk}")
        self.assertEqual(response.status_code, 404)

    def test_preview_token_serves_panel(self):
        token = issue_preview_token(self.run)
        response = self.client.get(f"/api/comics/preview/{token}/0.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"png-bytes")

    def test_bad_preview_token_404(self):
        response = self.client.get("/api/comics/preview/not-a-real-token/0.png")
        self.assertEqual(response.status_code, 404)

    def test_wrong_panel_404(self):
        token = issue_preview_token(self.run)
        response = self.client.get(f"/api/comics/preview/{token}/9.png")
        self.assertEqual(response.status_code, 404)

    def test_after_publish_public_image_works(self):
        self.run.status = ComicRun.Status.APPROVED
        self.run.approved_at = timezone.now()
        self.run.save(update_fields=["status", "approved_at"])
        result = publish_run(self.run.pk)
        response = self.client.get(f"/api/image/{self.art.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(result["id"], Article.objects.get(slug=result["slug"]).pk)


class ComicReviewQueueTests(TestCase):
    def setUp(self):
        self.series, _ = ComicSeries.objects.get_or_create(
            slug="rats-and-chickens",
            defaults={
                "name": "Rats and Chickens",
                "creator_name": "Walt Medeiros",
                "artist_name": "Walt Medeiros",
                "panel_count": 4,
                "is_active": True,
            },
        )
        self.staff = User.objects.create_user(
            username="queue-staff", password="x", is_staff=True
        )
        ComicRun.objects.create(
            series=self.series,
            status=ComicRun.Status.IN_REVIEW,
            script={"title": "Queued", "panels": []},
        )

    def test_review_queue_requires_auth(self):
        response = self.client.get("/api/comics/runs?status=in_review")
        self.assertEqual(response.status_code, 401)

    def test_review_queue_lists_in_review(self):
        self.client.force_login(self.staff)
        response = self.client.get("/api/comics/runs?status=in_review")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertGreaterEqual(len(body), 1)
        self.assertEqual(body[0]["status"], "in_review")
        self.assertIn("run_id", body[0])
        self.assertIn("script", body[0])


class ComicAdminActionTests(TestCase):
    def setUp(self):
        self.series, _ = ComicSeries.objects.get_or_create(
            slug="rats-and-chickens",
            defaults={
                "name": "Rats and Chickens",
                "creator_name": "Walt Medeiros",
                "artist_name": "Walt Medeiros",
                "panel_count": 4,
                "is_active": True,
            },
        )
        self.staff = User.objects.create_user(
            username="admin-staff", password="x", is_staff=True, is_superuser=True
        )

    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draw_panel",
        side_effect=_fake_draw,
    )
    @patch(
        "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
        return_value=_draft(),
    )
    def test_staff_can_approve_and_publish(self, _d, _draw):
        with patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            run = create_run(draw=True)
        result = approve_and_publish(run.pk, user=self.staff)
        run.refresh_from_db()
        self.assertEqual(run.status, ComicRun.Status.PUBLISHED)
        self.assertEqual(run.approved_by_id, self.staff.pk)
        self.assertTrue(Article.objects.filter(pk=result["id"]).exists())
