from django.test import SimpleTestCase

from config.email_config import CONSOLE_BACKEND, SMTP_BACKEND, email_settings_from_env


class EmailConfigTests(SimpleTestCase):
    def test_missing_smtp_uses_console(self):
        settings = email_settings_from_env({})
        self.assertEqual(settings["EMAIL_BACKEND"], CONSOLE_BACKEND)
        self.assertEqual(settings["DEFAULT_FROM_EMAIL"], "noreply@fallrivermirror.com")

    def test_host_user_and_password_use_smtp(self):
        settings = email_settings_from_env(
            {
                "EMAIL_HOST": "smtp.gmail.com",
                "EMAIL_HOST_USER": "mirror@gmail.com",
                "EMAIL_HOST_PASSWORD": "app-password",
            }
        )
        self.assertEqual(settings["EMAIL_BACKEND"], SMTP_BACKEND)
        self.assertEqual(settings["EMAIL_PORT"], 587)
        self.assertTrue(settings["EMAIL_USE_TLS"])
        self.assertFalse(settings["EMAIL_USE_SSL"])
        self.assertEqual(settings["DEFAULT_FROM_EMAIL"], "mirror@gmail.com")

    def test_explicit_backend_wins(self):
        settings = email_settings_from_env(
            {
                "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
                "EMAIL_HOST": "smtp.gmail.com",
                "EMAIL_HOST_USER": "mirror@gmail.com",
                "EMAIL_HOST_PASSWORD": "app-password",
            }
        )
        self.assertEqual(
            settings["EMAIL_BACKEND"],
            "django.core.mail.backends.locmem.EmailBackend",
        )

    def test_ssl_turns_tls_off(self):
        settings = email_settings_from_env(
            {
                "EMAIL_HOST": "smtp.gmail.com",
                "EMAIL_PORT": "465",
                "EMAIL_HOST_USER": "mirror@gmail.com",
                "EMAIL_HOST_PASSWORD": "app-password",
                "EMAIL_USE_SSL": "1",
            }
        )
        self.assertEqual(settings["EMAIL_PORT"], 465)
        self.assertTrue(settings["EMAIL_USE_SSL"])
        self.assertFalse(settings["EMAIL_USE_TLS"])
