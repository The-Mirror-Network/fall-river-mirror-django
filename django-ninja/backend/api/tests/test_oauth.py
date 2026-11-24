from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from api.models import SocialIdentity
from api.oauth import (
    OAuthProfile,
    dump_state,
    login_from_profile,
    safe_next,
)

User = get_user_model()

GITHUB_SETTINGS = {
    "OAUTH_GITHUB_CLIENT_ID": "gh-id",
    "OAUTH_GITHUB_CLIENT_SECRET": "gh-secret",
    "OAUTH_PUBLIC_URL": "http://testserver",
}


class SafeNextTests(TestCase):
    def test_rejects_open_redirect(self):
        self.assertEqual(safe_next("//evil.example"), "/")
        self.assertEqual(safe_next("https://evil.example"), "/")
        self.assertEqual(safe_next("/signin/"), "/signin/")


class LoginFromProfileTests(TestCase):
    def test_creates_user_and_identity(self):
        user = login_from_profile(
            OAuthProfile(
                provider="github",
                subject="99",
                email="hen@example.com",
                display_name="Hen House",
            )
        )
        self.assertEqual(user.email, "hen@example.com")
        self.assertEqual(user.first_name, "Hen")
        identity = SocialIdentity.objects.get(provider="github", subject="99")
        self.assertEqual(identity.user_id, user.pk)

    def test_links_existing_email(self):
        existing = User.objects.create_user(
            username="hen@example.com",
            email="hen@example.com",
            password="x",
        )
        user = login_from_profile(
            OAuthProfile(
                provider="google",
                subject="g-1",
                email="hen@example.com",
                display_name="",
            )
        )
        self.assertEqual(user.pk, existing.pk)
        self.assertTrue(
            SocialIdentity.objects.filter(user=existing, provider="google").exists()
        )

    def test_same_subject_reuses_user(self):
        first = login_from_profile(
            OAuthProfile("apple", "sub-1", "a@example.com", "Ann")
        )
        again = login_from_profile(
            OAuthProfile("apple", "sub-1", "a@example.com", "Ann")
        )
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(SocialIdentity.objects.filter(subject="sub-1").count(), 1)


class AuthRouteTests(TestCase):
    def test_providers_default_off(self):
        body = self.client.get("/api/auth/providers").json()
        self.assertEqual(
            body,
            {"github": False, "google": False, "apple": False, "facebook": False},
        )

    def test_me_anonymous(self):
        body = self.client.get("/api/auth/me").json()
        self.assertFalse(body["authenticated"])

    def test_unconfigured_start_redirects_home_error(self):
        response = self.client.get("/api/auth/github/start")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/signin/?error=oauth", response["Location"])

    @override_settings(**GITHUB_SETTINGS)
    def test_start_redirects_to_github(self):
        response = self.client.get("/api/auth/github/start?next=/chat/")
        self.assertEqual(response.status_code, 302)
        location = response["Location"]
        self.assertTrue(location.startswith("https://github.com/login/oauth/authorize"))
        self.assertIn("client_id=gh-id", location)
        self.assertIn("redirect_uri=http%3A%2F%2Ftestserver%2Fapi%2Fauth%2Fgithub%2Fcallback", location)

    @override_settings(
        OAUTH_FACEBOOK_CLIENT_ID="fb-id",
        OAUTH_FACEBOOK_CLIENT_SECRET="fb-secret",
        OAUTH_PUBLIC_URL="http://testserver",
    )
    def test_start_redirects_to_facebook(self):
        response = self.client.get("/api/auth/facebook/start")
        self.assertEqual(response.status_code, 302)
        location = response["Location"]
        self.assertTrue(
            location.startswith("https://www.facebook.com/v21.0/dialog/oauth")
        )
        self.assertIn("client_id=fb-id", location)
        self.assertIn("facebook%2Fcallback", location)

    def test_callback_bad_state(self):
        response = self.client.get(
            "/api/auth/github/callback?code=x&state=nope"
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/signin/?error=oauth", response["Location"])

    def test_callback_denied(self):
        response = self.client.get("/api/auth/google/callback?error=access_denied")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/signin/?error=denied", response["Location"])

    @override_settings(**GITHUB_SETTINGS)
    @patch("api.auth_routes.exchange_code")
    def test_callback_logs_in(self, mock_exchange):
        mock_exchange.return_value = OAuthProfile(
            provider="github",
            subject="42",
            email="rat@example.com",
            display_name="Rat",
        )
        state = dump_state("github", "/chat/")
        response = self.client.get(
            f"/api/auth/github/callback?code=abc&state={state}"
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/chat/")
        me = self.client.get("/api/auth/me").json()
        self.assertTrue(me["authenticated"])
        self.assertEqual(me["email"], "rat@example.com")
        self.assertEqual(me["provider"], "github")
        self.assertTrue(User.objects.filter(email="rat@example.com").exists())

    def test_logout(self):
        user = User.objects.create_user(username="hen", password="x")
        self.client.force_login(user)
        self.assertTrue(self.client.get("/api/auth/me").json()["authenticated"])
        self.assertEqual(self.client.post("/api/auth/logout").json(), {"ok": True})
        self.assertFalse(self.client.get("/api/auth/me").json()["authenticated"])
