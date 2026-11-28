"""Tests for admin email/username login.

Tests the EmailOrUsernameBackend authentication backend that allows Django admin
staff to sign in with either their email address or username.

Run with: python3 manage.py test api.tests.test_admin_email_login
"""

from django.contrib.auth import authenticate, get_user_model
from django.test import TestCase, Client

User = get_user_model()


class EmailOrUsernameBackendTests(TestCase):
    """Test EmailOrUsernameBackend authentication."""

    def setUp(self):
        """Create test users."""
        self.staff_user = User.objects.create_user(
            username="staffuser",
            email="staff@example.com",
            password="securepass123",
            is_staff=True,
            is_active=True,
        )
        
        self.inactive_user = User.objects.create_user(
            username="inactive",
            email="inactive@example.com",
            password="pass123",
            is_staff=True,
            is_active=False,
        )
        
        self.non_staff_user = User.objects.create_user(
            username="reader",
            email="reader@example.com",
            password="pass123",
            is_staff=False,
            is_active=True,
        )

    def test_authenticate_with_username(self):
        """Staff can authenticate with username + password."""
        user = authenticate(username="staffuser", password="securepass123")
        self.assertIsNotNone(user)
        self.assertEqual(user.username, "staffuser")

    def test_authenticate_with_email_lowercase(self):
        """Staff can authenticate with email + password (lowercase)."""
        user = authenticate(username="staff@example.com", password="securepass123")
        self.assertIsNotNone(user)
        self.assertEqual(user.username, "staffuser")

    def test_authenticate_with_email_uppercase(self):
        """Email authentication is case-insensitive."""
        user = authenticate(username="STAFF@EXAMPLE.COM", password="securepass123")
        self.assertIsNotNone(user)
        self.assertEqual(user.username, "staffuser")

    def test_authenticate_with_email_mixedcase(self):
        """Email authentication is case-insensitive (mixed case)."""
        user = authenticate(username="StAfF@ExAmPlE.CoM", password="securepass123")
        self.assertIsNotNone(user)
        self.assertEqual(user.username, "staffuser")

    def test_authenticate_wrong_password(self):
        """Authentication fails with wrong password."""
        user = authenticate(username="staffuser", password="wrongpass")
        self.assertIsNone(user)

    def test_authenticate_wrong_password_email(self):
        """Authentication fails with wrong password (email)."""
        user = authenticate(username="staff@example.com", password="wrongpass")
        self.assertIsNone(user)

    def test_authenticate_inactive_user(self):
        """Inactive users cannot authenticate."""
        user = authenticate(username="inactive", password="pass123")
        self.assertIsNone(user)

    def test_authenticate_inactive_user_email(self):
        """Inactive users cannot authenticate (email)."""
        user = authenticate(username="inactive@example.com", password="pass123")
        self.assertIsNone(user)

    def test_authenticate_nonexistent_username(self):
        """Authentication fails for nonexistent username."""
        user = authenticate(username="ghost", password="pass123")
        self.assertIsNone(user)

    def test_authenticate_nonexistent_email(self):
        """Authentication fails for nonexistent email."""
        user = authenticate(username="ghost@example.com", password="pass123")
        self.assertIsNone(user)

    def test_authenticate_duplicate_email_fails(self):
        """Authentication fails when email matches multiple users (non-unique email)."""
        # Create second user with same email
        User.objects.create_user(
            username="staff2",
            email="staff@example.com",
            password="anotherpass",
            is_staff=True,
        )
        
        # Authentication should fail (can't determine which user)
        user = authenticate(username="staff@example.com", password="securepass123")
        self.assertIsNone(user)
        
        # Username should still work
        user = authenticate(username="staffuser", password="securepass123")
        self.assertIsNotNone(user)

    def test_authenticate_none_username(self):
        """Authentication fails with None username."""
        user = authenticate(username=None, password="pass123")
        self.assertIsNone(user)

    def test_authenticate_none_password(self):
        """Authentication fails with None password."""
        user = authenticate(username="staffuser", password=None)
        self.assertIsNone(user)

    def test_non_staff_can_authenticate_backend(self):
        """Non-staff users can authenticate through backend (admin will block them)."""
        user = authenticate(username="reader", password="pass123")
        self.assertIsNotNone(user)
        self.assertEqual(user.username, "reader")


class AdminLoginTests(TestCase):
    """Test admin login form with email/username."""

    def setUp(self):
        """Create test users."""
        self.client = Client()
        
        self.staff_user = User.objects.create_user(
            username="admin",
            email="admin@example.com",
            password="adminpass",
            is_staff=True,
            is_superuser=True,
        )
        
        self.non_staff_user = User.objects.create_user(
            username="reader",
            email="reader@example.com",
            password="pass123",
            is_staff=False,
        )

    def test_admin_login_with_username(self):
        """Admin login works with username."""
        logged_in = self.client.login(username="admin", password="adminpass")
        self.assertTrue(logged_in)
        
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 200)

    def test_admin_login_with_email(self):
        """Admin login works with email."""
        logged_in = self.client.login(username="admin@example.com", password="adminpass")
        self.assertTrue(logged_in)
        
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 200)

    def test_admin_login_with_email_case_insensitive(self):
        """Admin login works with email (different case)."""
        logged_in = self.client.login(username="ADMIN@EXAMPLE.COM", password="adminpass")
        self.assertTrue(logged_in)
        
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 200)

    def test_admin_blocks_non_staff(self):
        """Non-staff users cannot access admin even if they authenticate."""
        logged_in = self.client.login(username="reader", password="pass123")
        self.assertTrue(logged_in)
        
        # Admin should redirect to login
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response.url)

    def test_admin_login_form_label(self):
        """Admin login form shows 'Username or email' label."""
        response = self.client.get("/admin/login/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Username or email")


class AllauthCompatibilityTests(TestCase):
    """Verify EmailOrUsernameBackend doesn't break allauth email-code flow."""

    def test_allauth_backend_still_in_settings(self):
        """Allauth-compatible backend is still configured."""
        from django.conf import settings
        self.assertIn(
            "api.auth_backends.SafeAllauthBackend",
            settings.AUTHENTICATION_BACKENDS
        )

    def test_allauth_backend_after_custom_backend(self):
        """EmailOrUsernameBackend is listed before allauth backend."""
        from django.conf import settings
        backends = settings.AUTHENTICATION_BACKENDS
        custom_idx = backends.index("api.auth_backends.EmailOrUsernameBackend")
        allauth_idx = backends.index("api.auth_backends.SafeAllauthBackend")
        self.assertLess(custom_idx, allauth_idx)
