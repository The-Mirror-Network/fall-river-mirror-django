from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class UserProfile(models.Model):
    """One profile per auth user — Stripe and token usage hang off this row."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    stripe_customer_id = models.CharField(max_length=255, blank=True, null=True)
    is_subscribed = models.BooleanField(default=False)
    mailing_asked = models.BooleanField(default=False)
    confirm_token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    unsubscribe_token = models.CharField(max_length=64, unique=True, null=True, blank=True)

    class Meta:
        db_table = "user_profiles"

    def __str__(self) -> str:
        return f"Profile for {self.user}"


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.create(user=instance)
