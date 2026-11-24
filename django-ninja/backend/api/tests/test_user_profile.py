from django.contrib.auth import get_user_model
from django.test import TestCase

from api.models import UserProfile

User = get_user_model()


class UserProfileTests(TestCase):
    def test_creating_user_creates_profile(self):
        user = User.objects.create_user(
            username="hen",
            email="hen@example.com",
            password="test-password",
        )
        profile = UserProfile.objects.get(user=user)
        self.assertEqual(user.profile.pk, profile.pk)
        self.assertFalse(profile.is_subscribed)
        self.assertIn(profile.stripe_customer_id, (None, ""))

    def test_second_save_does_not_duplicate_profile(self):
        user = User.objects.create_user(username="rat", password="test-password")
        user.email = "rat@example.com"
        user.save()
        self.assertEqual(UserProfile.objects.filter(user=user).count(), 1)
