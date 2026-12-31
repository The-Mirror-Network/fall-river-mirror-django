from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from api.models import Article, UserProfile
from api.models.category import get_uncategorized

User = get_user_model()


@override_settings(
    OAUTH_PUBLIC_URL="https://mirror.example",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class MailingListTests(TestCase):
    def test_join_creates_one_reader_and_waits_for_confirm(self):
        response = self.client.post(
            "/api/mailing-list/join",
            data={"email": " Reader@Example.com "},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "confirm_sent")
        self.assertEqual(User.objects.filter(email="reader@example.com").count(), 1)
        user = User.objects.get(email="reader@example.com")
        self.assertEqual(user.username, "reader@example.com")
        self.assertFalse(user.has_usable_password())
        profile = user.profile
        self.assertFalse(profile.is_subscribed)
        self.assertTrue(profile.mailing_asked)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(profile.confirm_token, mail.outbox[0].body)

        again = self.client.post(
            "/api/mailing-list/join",
            data={"email": "reader@example.com"},
            content_type="application/json",
        )
        self.assertEqual(again.status_code, 200)
        self.assertEqual(User.objects.filter(email="reader@example.com").count(), 1)

    def test_confirm_subscribes_and_unsubscribe_keeps_the_account(self):
        self.client.post(
            "/api/mailing-list/join",
            data={"email": "reader@example.com"},
            content_type="application/json",
        )
        token = UserProfile.objects.get(user__email="reader@example.com").confirm_token
        confirmed = self.client.post(
            "/api/mailing-list/confirm",
            data={"token": token},
            content_type="application/json",
        )
        self.assertEqual(confirmed.status_code, 200)
        profile = UserProfile.objects.get(user__email="reader@example.com")
        self.assertTrue(profile.is_subscribed)
        self.assertIsNone(profile.confirm_token)

        stopped = self.client.post(
            "/api/mailing-list/unsubscribe",
            data={"token": profile.unsubscribe_token},
            content_type="application/json",
        )
        self.assertEqual(stopped.status_code, 200)
        profile.refresh_from_db()
        self.assertFalse(profile.is_subscribed)
        self.assertEqual(User.objects.filter(email="reader@example.com").count(), 1)

    def test_chat_yes_subscribes_the_signed_in_reader(self):
        user = User.objects.create_user(
            username="reader@example.com",
            email="reader@example.com",
        )
        user.set_unusable_password()
        user.save()
        self.client.force_login(user)
        me = self.client.get("/api/mailing-list/me")
        self.assertTrue(me.json()["ask"])
        self.assertFalse(me.json()["subscribed"])

        answer = self.client.post(
            "/api/mailing-list/answer",
            data={"yes": True},
            content_type="application/json",
        )
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()["status"], "subscribed")
        profile = user.profile
        profile.refresh_from_db()
        self.assertTrue(profile.is_subscribed)
        later = self.client.get("/api/mailing-list/me")
        self.assertFalse(later.json()["ask"])

    def test_chat_no_can_still_join_from_the_signup_link(self):
        user = User.objects.create_user(
            username="reader@example.com",
            email="reader@example.com",
        )
        self.client.force_login(user)
        declined = self.client.post(
            "/api/mailing-list/answer",
            data={"yes": False},
            content_type="application/json",
        )
        self.assertEqual(declined.json()["status"], "declined")
        self.client.logout()
        joined = self.client.post(
            "/api/mailing-list/join",
            data={"email": "reader@example.com"},
            content_type="application/json",
        )
        self.assertEqual(joined.json()["status"], "confirm_sent")
        self.assertEqual(User.objects.filter(email="reader@example.com").count(), 1)

    def test_weekly_sends_one_note_per_subscriber(self):
        Article.objects.create(
            category=get_uncategorized(),
            title="Council votes on the levy",
            slug="council-votes-on-the-levy",
            published_at=timezone.now(),
        )
        user = User.objects.create_user(
            username="reader@example.com",
            email="reader@example.com",
        )
        profile = user.profile
        profile.is_subscribed = True
        profile.unsubscribe_token = "stop-token"
        profile.save()
        from api.mailing import send_weekly

        result = send_weekly()
        self.assertEqual(result["sent"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Council votes on the levy", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["reader@example.com"])
        self.assertIn("stop-token", mail.outbox[0].body)
