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

    def test_get_gate_with_cookie_is_unlocked(self):
        self.client.cookies[CHAT_GATE_COOKIE] = signed_chat_cookie(
            "reader@example.com"
        )
        response = self.client.get("/api/chat/gate")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["unlocked"])
        self.assertEqual(body["email"], "reader@example.com")

    def test_chat_without_cookie_is_401(self):
        response = self.client.post(
            "/api/chat",
            data={"q": "hi"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "Email required to use chat.")

    def test_chat_with_cookie_empty_query_is_200(self):
        self.client.cookies[CHAT_GATE_COOKIE] = signed_chat_cookie(
            "tester@example.com"
        )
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
