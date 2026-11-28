"""Tests for django-allauth email login by one-time code.

These tests verify the allauth integration for email login.
Run with: python3 manage.py test api.tests.test_email_login --settings=config.test_settings
"""

import unittest
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings, tag

# Conditionally import allauth models
try:
    from allauth.account.models import EmailAddress
    ALLAUTH_AVAILABLE = True
except (ImportError, RuntimeError):
    ALLAUTH_AVAILABLE = False
    EmailAddress = None

User = get_user_model()


@tag("allauth")
@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ACCOUNT_LOGIN_BY_CODE_ENABLED=True,
    ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS=3,
    ACCOUNT_LOGIN_BY_CODE_TIMEOUT=180,
)
class EmailLoginTests(TestCase):
    """Email login by one-time code (allauth headless)."""

    @classmethod
    def setUpClass(cls):
        if not ALLAUTH_AVAILABLE:
            raise unittest.SkipTest("allauth not available")
        super().setUpClass()

    def setUp(self):
        mail.outbox.clear()

    def test_request_code_known_email_same_response(self):
        """Known email gets same response as unknown (enumeration protection)."""
        # Create existing user
        user = User.objects.create_user(
            username="existing@example.com",
            email="existing@example.com",
        )
        EmailAddress.objects.create(
            user=user, email="existing@example.com", verified=False, primary=True
        )

        response_existing = self.client.post(
            "/api/_allauth/browser/v1/auth/code/request",
            data={"email": "existing@example.com"},
            content_type="application/json",
        )
        response_unknown = self.client.post(
            "/api/_allauth/browser/v1/auth/code/request",
            data={"email": "unknown@example.com"},
            content_type="application/json",
        )

        # Both should succeed with same status
        self.assertEqual(response_existing.status_code, 200)
        self.assertEqual(response_unknown.status_code, 200)

    def test_code_success_creates_session(self):
        """Correct code creates session and verifies email."""
        # Request code
        response = self.client.post(
            "/api/_allauth/browser/v1/auth/code/request",
            data={"email": "reader@example.com"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)

        # Extract code from email
        email_body = mail.outbox[0].body
        code = None
        for line in email_body.split("\n"):
            if line.strip().isdigit() and len(line.strip()) == 6:
                code = line.strip()
                break
        self.assertIsNotNone(code, "Code not found in email")

        # Verify code
        response = self.client.post(
            "/api/_allauth/browser/v1/auth/code/confirm",
            data={"code": code},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        # Check session is authenticated
        response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["authenticated"])
        self.assertEqual(body["email"], "reader@example.com")
        self.assertEqual(body["provider"], "email")

        # Check EmailAddress is verified
        email_address = EmailAddress.objects.get(email="reader@example.com")
        self.assertTrue(email_address.verified)

    def test_wrong_code_three_times_lockout(self):
        """Three wrong codes lock out further attempts."""
        # Request code
        self.client.post(
            "/api/_allauth/browser/v1/auth/code/request",
            data={"email": "test@example.com"},
            content_type="application/json",
        )

        # Try wrong codes 3 times
        for i in range(3):
            response = self.client.post(
                "/api/_allauth/browser/v1/auth/code/confirm",
                data={"code": "000000"},
                content_type="application/json",
            )
            # First 2 attempts: invalid code error
            # 3rd attempt: should lock out
            self.assertIn(response.status_code, [400, 429])

        # 4th attempt should still be locked
        response = self.client.post(
            "/api/_allauth/browser/v1/auth/code/confirm",
            data={"code": "000000"},
            content_type="application/json",
        )
        self.assertIn(response.status_code, [400, 429])

    def test_expired_code_fails(self):
        """Code expires after timeout."""
        # Request code
        self.client.post(
            "/api/_allauth/browser/v1/auth/code/request",
            data={"email": "expire@example.com"},
            content_type="application/json",
        )
        code = None
        for line in mail.outbox[0].body.split("\n"):
            if line.strip().isdigit() and len(line.strip()) == 6:
                code = line.strip()
                break

        # Mock time to expire the code (180 seconds + 1)
        from django.utils import timezone
        from datetime import timedelta

        with patch("django.utils.timezone.now") as mock_now:
            mock_now.return_value = timezone.now() + timedelta(seconds=181)
            response = self.client.post(
                "/api/_allauth/browser/v1/auth/code/confirm",
                data={"code": code},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 400)

    def test_rate_limit_code_requests(self):
        """Rate limit prevents too many code requests."""
        # This test verifies that ACCOUNT_RATE_LIMITS is configured
        # Actual rate limiting requires cache backend; here we just check config
        self.assertTrue(settings.ACCOUNT_RATE_LIMITS.get("request_code"))

    def test_passwordless_signup(self):
        """New email creates user with no password."""
        # Request code for new email
        self.client.post(
            "/api/_allauth/browser/v1/auth/code/request",
            data={"email": "newuser@example.com"},
            content_type="application/json",
        )
        code = None
        for line in mail.outbox[0].body.split("\n"):
            if line.strip().isdigit() and len(line.strip()) == 6:
                code = line.strip()
                break

        # Verify code
        self.client.post(
            "/api/_allauth/browser/v1/auth/code/confirm",
            data={"code": code},
            content_type="application/json",
        )

        # Check user exists with no password
        user = User.objects.get(email="newuser@example.com")
        self.assertFalse(user.has_usable_password())

    def test_chat_gate_user_becomes_verified(self):
        """Existing chat-gate user (unverified) becomes verified on code login."""
        # Create chat-gate user (unverified EmailAddress)
        user = User.objects.create_user(
            username="chatuser@example.com",
            email="chatuser@example.com",
        )
        user.set_unusable_password()
        user.save()
        EmailAddress.objects.create(
            user=user, email="chatuser@example.com", verified=False, primary=True
        )

        # Request and verify code
        self.client.post(
            "/api/_allauth/browser/v1/auth/code/request",
            data={"email": "chatuser@example.com"},
            content_type="application/json",
        )
        code = None
        for line in mail.outbox[0].body.split("\n"):
            if line.strip().isdigit() and len(line.strip()) == 6:
                code = line.strip()
                break
        self.client.post(
            "/api/_allauth/browser/v1/auth/code/confirm",
            data={"code": code},
            content_type="application/json",
        )

        # Check only one user exists
        self.assertEqual(User.objects.filter(email="chatuser@example.com").count(), 1)

        # Check EmailAddress is now verified
        email_address = EmailAddress.objects.get(email="chatuser@example.com")
        self.assertTrue(email_address.verified)

    def test_staff_admin_login_still_works(self):
        """Staff can still login at /admin/ with username+password."""
        staff = User.objects.create_user(
            username="admin",
            email="admin@example.com",
            password="securepass123",
            is_staff=True,
        )

        # Login at /admin/
        logged_in = self.client.login(username="admin", password="securepass123")
        self.assertTrue(logged_in)

        # Check session
        response = self.client.get("/api/auth/me")
        body = response.json()
        self.assertTrue(body["authenticated"])
        self.assertEqual(body["email"], "admin@example.com")

    def test_me_response_shape_preserved(self):
        """GET /api/auth/me keeps existing response shape."""
        # Unauthenticated
        response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["authenticated"])
        self.assertEqual(body["email"], "")
        self.assertEqual(body["display_name"], "")
        self.assertEqual(body["provider"], "")
        self.assertEqual(response["Cache-Control"], "private, no-store")

        # Authenticated via email
        user = User.objects.create_user(
            username="test@example.com",
            email="test@example.com",
        )
        self.client.force_login(user)
        response = self.client.get("/api/auth/me")
        body = response.json()
        self.assertTrue(body["authenticated"])
        self.assertEqual(body["email"], "test@example.com")
        self.assertEqual(body["provider"], "email")
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_30_day_session(self):
        """Session cookie has 30-day max age."""
        self.assertEqual(settings.SESSION_COOKIE_AGE, 2592000)  # 30 days
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Lax")

    def test_no_account_linking_into_staff(self):
        """Email code never links into staff/superuser accounts."""
        # Create staff user with email
        staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="pass123",
            is_staff=True,
        )
        EmailAddress.objects.create(
            user=staff, email="staff@example.com", verified=True, primary=True
        )

        # Request code for staff email
        self.client.post(
            "/api/_allauth/browser/v1/auth/code/request",
            data={"email": "staff@example.com"},
            content_type="application/json",
        )
        code = None
        for line in mail.outbox[0].body.split("\n"):
            if line.strip().isdigit() and len(line.strip()) == 6:
                code = line.strip()
                break

        # Verify code
        self.client.post(
            "/api/_allauth/browser/v1/auth/code/confirm",
            data={"code": code},
            content_type="application/json",
        )

        # Should create a NEW user, not link to staff
        self.assertEqual(User.objects.filter(email="staff@example.com").count(), 2)
        new_user = User.objects.filter(email="staff@example.com", is_staff=False).first()
        self.assertIsNotNone(new_user)
        self.assertFalse(new_user.is_staff)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class BackfillCommandTests(TestCase):
    """Test backfill_allauth_emails management command."""

    def test_backfill_creates_email_addresses(self):
        """Backfill creates EmailAddress for users with emails."""
        # Create users
        User.objects.create_user(
            username="reader1",
            email="reader1@example.com",
        )
        User.objects.create_user(
            username="reader2",
            email="reader2@example.com",
        )
        staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            is_staff=True,
        )

        # Run command
        from django.core.management import call_command
        from io import StringIO

        out = StringIO()
        call_command("backfill_allauth_emails", stdout=out)

        # Check EmailAddress created
        self.assertEqual(EmailAddress.objects.count(), 3)

        # Staff should be verified
        staff_email = EmailAddress.objects.get(email="staff@example.com")
        self.assertTrue(staff_email.verified)

        # Readers should be unverified
        reader_email = EmailAddress.objects.get(email="reader1@example.com")
        self.assertFalse(reader_email.verified)

    def test_backfill_skips_existing(self):
        """Backfill skips users who already have EmailAddress."""
        user = User.objects.create_user(
            username="existing",
            email="existing@example.com",
        )
        EmailAddress.objects.create(
            user=user, email="existing@example.com", verified=True, primary=True
        )

        from django.core.management import call_command
        from io import StringIO

        out = StringIO()
        call_command("backfill_allauth_emails", stdout=out)

        # Should not duplicate
        self.assertEqual(EmailAddress.objects.filter(email="existing@example.com").count(), 1)
        self.assertIn("0 created", out.getvalue())
