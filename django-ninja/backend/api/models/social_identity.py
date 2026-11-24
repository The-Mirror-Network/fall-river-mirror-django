from django.conf import settings
from django.db import models


class SocialIdentity(models.Model):
    """One GitHub, Google, Apple, or Facebook subject linked to a Django user."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_identities",
    )
    provider = models.CharField(max_length=16)
    subject = models.CharField(max_length=255)
    email = models.EmailField(blank=True)
    display_name = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "social_identities"
        constraints = [
            models.UniqueConstraint(
                fields=("provider", "subject"),
                name="social_identity_provider_subject",
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider}:{self.subject}"
