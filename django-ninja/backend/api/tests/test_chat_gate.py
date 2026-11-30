from django.contrib.auth import get_user_model
from django.test import TestCase

from api.chat_gate import CHAT_GATE_COOKIE, signed_chat_cookie
from api.models import UserProfile

User = get_user_model()


class ChatGateApiTests(TestCase):
    def test_post_gate_creates_user_profile_and_cookie(self):
        response = self.client.post(
            "/api/chat/gate",
            data={"email": " Reader@Example.com "},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["unlocked"])
        self.assertEqual(body["email"], "reader@example.com")
        self.assertIn(CHAT_GATE_COOKIE, response.cookies)
        self.assertTrue(response.cookies[CHAT_GATE_COOKIE]["httponly"])

        user = User.objects.get(email="reader@example.com")
        self.assertFalse(user.has_usable_password())
        self.assertIsNotNone(user.last_login)
        self.assertTrue(UserProfile.objects.filter(user=user).exists())

    def test_same_email_does_not_duplicate_user(self):
        payload = {"email": "reader@example.com"}
        first = self.client.post(
            "/api/chat/gate",
            data=payload,
            content_type="application/json",
        )
        second = self.client.post(
            "/api/chat/gate",
            data=payload,
            content_type="application/json",
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(User.objects.filter(email="reader@example.com").count(), 1)

    def test_invalid_email_returns_400(self):
        response = self.client.post(
            "/api/chat/gate",
            data={"email": "not-an-email"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["unlocked"])
        self.assertFalse(User.objects.exists())

    def test_get_gate_without_cookie_is_locked(self):
        response = self.client.get("/api/chat/gate")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["unlocked"])

    def test_get_gate_with_cookie_stays_locked(self):
        self.client.cookies[CHAT_GATE_COOKIE] = signed_chat_cookie(
            "reader@example.com"
        )
        response = self.client.get("/api/chat/gate")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["unlocked"])
        self.assertEqual(body["email"], "")

    def test_logout_clears_chat_cookie_and_locks_gate(self):
        user = User.objects.create_user(
            username="reader@example.com",
            email="reader@example.com",
        )
        self.client.force_login(user)
        self.client.cookies[CHAT_GATE_COOKIE] = signed_chat_cookie(
            "reader@example.com"
        )
        response = self.client.post("/api/auth/logout")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True})
        self.assertEqual(response.cookies[CHAT_GATE_COOKIE].value, "")
        gate = self.client.get("/api/chat/gate")
        self.assertFalse(gate.json()["unlocked"])

    def test_chat_without_auth_is_401(self):
        response = self.client.post(
            "/api/chat",
            data={"q": "hi"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "Sign in to use chat.")

    def test_chat_with_authenticated_user_empty_query_is_200(self):
        user = User.objects.create_user(
            username="tester@example.com",
            email="tester@example.com",
        )
        self.client.force_login(user)
        response = self.client.post(
            "/api/chat",
            data={"q": ""},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Ask a question", response.json()["answer"])


class ChatGateHelperTests(TestCase):
    def test_username_collision_gets_suffix(self):
        User.objects.create_user(
            username="reader@example.com",
            email="other@example.com",
            password="x",
        )
        from api.chat_gate import get_or_create_reader

        user, created = get_or_create_reader("reader@example.com")
        self.assertTrue(created)
        self.assertEqual(user.email, "reader@example.com")
        self.assertNotEqual(user.username, "reader@example.com")
        self.assertFalse(user.has_usable_password())


class ChatAuthenticationTests(TestCase):
    """Tests for authenticated chat access."""

    def test_authenticated_user_can_use_chat(self):
        user = User.objects.create_user(
            username="chatuser@example.com",
            email="chatuser@example.com",
        )
        self.client.force_login(user)
        response = self.client.post(
            "/api/chat",
            data={"q": "hi"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["answer"].startswith("Hi."))

    def test_gate_status_authenticated(self):
        user = User.objects.create_user(
            username="authuser@example.com",
            email="authuser@example.com",
        )
        self.client.force_login(user)
        response = self.client.get("/api/chat/gate")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["unlocked"])
        self.assertEqual(body["email"], "authuser@example.com")

    def test_gate_status_unauthenticated(self):
        response = self.client.get("/api/chat/gate")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["unlocked"])

    def test_chat_with_session_ignores_cookie(self):
        """Authenticated session takes precedence over cookie."""
        user = User.objects.create_user(
            username="session@example.com",
            email="session@example.com",
        )
        self.client.force_login(user)
        # Set a different email in the cookie
        self.client.cookies[CHAT_GATE_COOKIE] = signed_chat_cookie(
            "different@example.com"
        )
        response = self.client.post(
            "/api/chat",
            data={"q": "hi"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["answer"].startswith("Hi."))
