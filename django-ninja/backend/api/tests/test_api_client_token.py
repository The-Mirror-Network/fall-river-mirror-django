"""ApiClientToken model, auth helper, Ninja scopes, and write audit."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from api.client_auth import lookup_api_token, resolve_http_principal
from api.models import ApiClientToken, ApiClientTokenAudit, ComicRun, ComicSeries
from api.models.api_client_token import (
    DEFAULT_TOKEN_SCOPES,
    SCOPE_COMICS_CREATE,
    SCOPE_COMICS_PUBLISH,
    SCOPE_COMICS_READ,
    SCOPE_COMICS_REVIEW,
    generate_token_plaintext,
    hash_token,
)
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


def _mint_token(*, name="Alfred", scopes=None, **kwargs) -> tuple[ApiClientToken, str]:
    plaintext = generate_token_plaintext()
    row = ApiClientToken(
        name=name,
        scopes=list(scopes if scopes is not None else DEFAULT_TOKEN_SCOPES),
        **kwargs,
    )
    row.assign_plaintext(plaintext)
    row.save()
    return row, plaintext


class ApiClientTokenModelTests(TestCase):
    def test_mint_persists_hash_and_prefix_only(self):
        row, plaintext = _mint_token()
        row.refresh_from_db()
        self.assertTrue(plaintext.startswith("frm_"))
        self.assertEqual(row.token_prefix, plaintext[:12])
        self.assertEqual(row.token_hash, hash_token(plaintext))
        self.assertNotIn(plaintext, [row.token_hash, row.token_prefix, row.name])
        self.assertEqual(lookup_api_token(plaintext), row)
        self.assertIsNone(lookup_api_token(plaintext[:-1]))
        self.assertIsNone(lookup_api_token(plaintext + "x"))

    def test_expired_and_revoked_rejected(self):
        _row, plaintext = _mint_token(
            expires_at=timezone.now() - timedelta(hours=1),
        )
        # lookup still finds the row by hash; is_active / resolve reject it
        found = lookup_api_token(plaintext)
        self.assertIsNotNone(found)
        self.assertFalse(found.is_active)

        row2, plaintext2 = _mint_token(name="Revoked")
        row2.revoke()
        self.assertFalse(lookup_api_token(plaintext2).is_active)


class ApiClientTokenAuthHelperTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="tok-staff", password="x", is_staff=True
        )
        self.token, self.plaintext = _mint_token()
        self.rf = RequestFactory()

    def test_bearer_token_succeeds(self):
        request = self.rf.get("/")
        request.META["HTTP_AUTHORIZATION"] = f"Bearer {self.plaintext}"
        request.user = AnonymousUser()
        principal = resolve_http_principal(request)
        self.assertIsNotNone(principal)
        self.assertEqual(principal.kind, "token")
        self.assertEqual(principal.token.pk, self.token.pk)

    def test_bad_bearer_does_not_fall_through_to_service_key(self):
        request = self.rf.get("/")
        request.META["HTTP_AUTHORIZATION"] = "Bearer frm_not-a-real-token-value-xxxxx"
        request.META["HTTP_X_COMICS_SERVICE_KEY"] = "shared-key"
        request.user = AnonymousUser()
        with override_settings(COMICS_SERVICE_KEY="shared-key"):
            self.assertIsNone(resolve_http_principal(request))

    @override_settings(COMICS_SERVICE_KEY="shared-key")
    def test_service_key_header_and_bearer_still_work(self):
        request = self.rf.get("/")
        request.META["HTTP_X_COMICS_SERVICE_KEY"] = "shared-key"
        request.user = AnonymousUser()
        principal = resolve_http_principal(request)
        self.assertEqual(principal.kind, "service-key")
        self.assertIn(SCOPE_COMICS_PUBLISH, principal.scopes)

        request2 = self.rf.get("/")
        request2.META["HTTP_AUTHORIZATION"] = "Bearer shared-key"
        request2.user = AnonymousUser()
        principal2 = resolve_http_principal(request2)
        self.assertEqual(principal2.kind, "service-key")


class ApiClientTokenNinjaScopeTests(TestCase):
    def setUp(self):
        get_uncategorized()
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
        self.staff = User.objects.create_user(
            username="scope-staff", password="x", is_staff=True
        )
        self.read_token, self.read_key = _mint_token(
            name="read-only", scopes=[SCOPE_COMICS_READ]
        )
        self.create_token, self.create_key = _mint_token(
            name="creator",
            scopes=[SCOPE_COMICS_READ, SCOPE_COMICS_CREATE],
        )
        self.review_token, self.review_key = _mint_token(
            name="reviewer",
            scopes=[SCOPE_COMICS_READ, SCOPE_COMICS_REVIEW],
        )
        self.publish_token, self.publish_key = _mint_token(
            name="publisher",
            scopes=[SCOPE_COMICS_READ, SCOPE_COMICS_REVIEW, SCOPE_COMICS_PUBLISH],
        )

    def _auth(self, key: str):
        return {"HTTP_AUTHORIZATION": f"Bearer {key}"}

    def test_anonymous_401(self):
        response = self.client.get("/api/comics/runs")
        self.assertEqual(response.status_code, 401)

    def test_read_can_list_not_create(self):
        response = self.client.get("/api/comics/runs", **self._auth(self.read_key))
        self.assertEqual(response.status_code, 200)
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
            denied = self.client.post(
                "/api/comics",
                data={"no_image": True},
                content_type="application/json",
                **self._auth(self.read_key),
            )
        self.assertEqual(denied.status_code, 403)

    def test_create_scope_can_create_mocked(self):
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
            response = self.client.post(
                "/api/comics",
                data={"no_image": True},
                content_type="application/json",
                **self._auth(self.create_key),
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "draft")
        self.assertTrue(
            ApiClientTokenAudit.objects.filter(
                action="POST /api/comics", success=True
            ).exists()
        )
        # list/get must not audit
        self.client.get("/api/comics/runs", **self._auth(self.create_key))
        self.assertFalse(
            ApiClientTokenAudit.objects.filter(action__startswith="GET").exists()
        )

    def test_review_approve_reject_and_publish_gate(self):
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
            created = self.client.post(
                "/api/comics",
                data={"no_image": True},
                content_type="application/json",
                **self._auth(self.create_key),
            ).json()
        run_id = created["run_id"]
        ComicRun.objects.filter(pk=run_id).update(status=ComicRun.Status.IN_REVIEW)

        denied_approve = self.client.post(
            f"/api/comics/runs/{run_id}/approve",
            content_type="application/json",
            **self._auth(self.create_key),
        )
        self.assertEqual(denied_approve.status_code, 403)
        self.assertTrue(
            ApiClientTokenAudit.objects.filter(
                success=False, status=403, action__contains="approve"
            ).exists()
        )

        ok = self.client.post(
            f"/api/comics/runs/{run_id}/approve",
            content_type="application/json",
            **self._auth(self.review_key),
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["status"], "approved")

        # Without publish scope → 403 even when approved
        denied_pub = self.client.post(
            "/api/comics/publish",
            data={"run_id": run_id},
            content_type="application/json",
            **self._auth(self.review_key),
        )
        self.assertEqual(denied_pub.status_code, 403)

        published = self.client.post(
            "/api/comics/publish",
            data={"run_id": run_id},
            content_type="application/json",
            **self._auth(self.publish_key),
        )
        self.assertEqual(published.status_code, 200)

    def test_staff_session_still_passes(self):
        self.client.force_login(self.staff)
        response = self.client.get("/api/comics/runs")
        self.assertEqual(response.status_code, 200)

    @override_settings(COMICS_SERVICE_KEY="test-comics-key")
    def test_service_key_header_still_works(self):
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
            response = self.client.post(
                "/api/comics",
                data={"no_image": True},
                content_type="application/json",
                HTTP_X_COMICS_SERVICE_KEY="test-comics-key",
            )
        self.assertEqual(response.status_code, 200)

    def test_expired_token_401(self):
        _row, key = _mint_token(
            name="expired",
            scopes=[SCOPE_COMICS_READ],
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        response = self.client.get("/api/comics/runs", **self._auth(key))
        self.assertEqual(response.status_code, 401)
