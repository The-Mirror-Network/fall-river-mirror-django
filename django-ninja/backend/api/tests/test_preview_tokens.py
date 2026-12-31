"""Stable HMAC preview tokens (reuse until expiry + legacy TimestampSigner)."""

from __future__ import annotations

import time
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.signing import TimestampSigner
from django.test import TestCase, override_settings
from django.utils import timezone

from api.comics import (
    _PREVIEW_SALT,
    _hash_token,
    get_or_issue_preview_token,
    run_to_api_dict,
    verify_preview_token,
)
from api.models import ComicRun, ComicSeries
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
            ),
            series_name="Rats and Chickens",
        ),
        meta={
            "source": "anchors",
            "storyline": StorylinePlan(
                chosen="Fence", narrative="A fence dispute.", tone="goofy"
            ).to_dict(),
        },
    )


class StablePreviewTokenTests(TestCase):
    def setUp(self):
        get_uncategorized()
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
        with patch(
            "app.agent_kit.agents.comic_creators.rats_and_chickens_creator.RatsAndChickensCreator.draft",
            return_value=_draft(),
        ), patch(
            "api.storylines.pick_recent_open_storyline_for_comic",
            return_value=type("S", (), {"pk": 1, "slug": "test-storyline"})(),
        ), patch(
            "api.storylines.storyline_anchor_lines",
            return_value=["Storyline question: q", "Storyline summary: s", "anchor"],
        ):
            from api.comics import create_run

            self.run = create_run(draw=False)

    def test_run_to_api_dict_reuses_preview_url(self):
        first = run_to_api_dict(self.run)
        second = run_to_api_dict(self.run)
        self.assertEqual(
            first["panels"][0]["preview_url"],
            second["panels"][0]["preview_url"],
        )
        self.assertEqual(
            first["panels"][0]["preview_path"],
            second["panels"][0]["preview_path"],
        )
        token = get_or_issue_preview_token(self.run)
        # First URL still verifies after second serialize
        self.assertEqual(verify_preview_token(token).pk, self.run.pk)

    @override_settings(DJANGO_PUBLIC_URL="https://example.test")
    def test_preview_url_absolute_when_public_url_set(self):
        payload = run_to_api_dict(self.run)
        url = payload["panels"][0]["preview_url"]
        path = payload["panels"][0]["preview_path"]
        self.assertTrue(url.startswith("https://example.test/api/comics/preview/"))
        self.assertTrue(path.startswith("/api/comics/preview/"))

    def test_expired_token_rotates(self):
        from api.comics import _preview_ttl_seconds

        token1 = get_or_issue_preview_token(self.run)
        self.run.preview_token_issued_at = timezone.now() - timedelta(hours=100)
        self.run.save(update_fields=["preview_token_issued_at", "updated_at"])
        self.run.refresh_from_db()
        with override_settings(COMIC_PREVIEW_TOKEN_TTL_HOURS=1):
            self.assertGreaterEqual(
                (timezone.now() - self.run.preview_token_issued_at).total_seconds(),
                _preview_ttl_seconds(),
            )
            # issued_at is second-resolution; wait so a remint cannot collide.
            time.sleep(1.05)
            token2 = get_or_issue_preview_token(self.run)
            self.assertNotEqual(token1, token2)
            self.assertIsNone(verify_preview_token(token1))
            self.assertEqual(verify_preview_token(token2).pk, self.run.pk)

    def test_legacy_timestamp_signer_still_verifies(self):
        legacy = TimestampSigner(salt=_PREVIEW_SALT).sign(str(self.run.pk))
        self.run.preview_token_hash = _hash_token(legacy)
        self.run.preview_token_issued_at = None
        self.run.save(
            update_fields=["preview_token_hash", "preview_token_issued_at", "updated_at"]
        )
        self.assertEqual(verify_preview_token(legacy).pk, self.run.pk)

    def test_wrong_token_404(self):
        self.client.force_login(
            User.objects.create_user(username="prev-staff", password="x", is_staff=True)
        )
        response = self.client.get("/api/comics/preview/not-a-token/0.png")
        self.assertEqual(response.status_code, 404)

    def test_list_runs_does_not_rotate(self):
        self.client.force_login(
            User.objects.create_user(username="list-staff", password="x", is_staff=True)
        )
        ComicRun.objects.filter(pk=self.run.pk).update(status=ComicRun.Status.IN_REVIEW)
        first = self.client.get("/api/comics/runs?status=in_review").json()
        second = self.client.get("/api/comics/runs?status=in_review").json()
        self.assertEqual(first[0]["panels"][0]["preview_url"], second[0]["panels"][0]["preview_url"])
        path = first[0]["panels"][0]["preview_path"]
        # Path still serves (no art → 404 for missing image, but token must be accepted;
        # without art the endpoint 404s for missing image — issue a token check via verify)
        token = path.split("/")[-2]
        self.assertEqual(verify_preview_token(token).pk, self.run.pk)
