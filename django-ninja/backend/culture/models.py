"""Culture section models — People first; more subsections later."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models

from culture.common import stamp_published_at

INFLUENCER_MIN_FOLLOWERS = 5000


class Person(models.Model):
    """One Fall River person (famous or influencer) for the Culture section."""

    class Category(models.TextChoices):
        FAMOUS = "famous", "Famous"
        INFLUENCER = "influencer", "Influencer"

    class Connection(models.TextChoices):
        BORN = "born", "Born"
        RAISED = "raised", "Raised"
        BORN_AND_RAISED = "born_and_raised", "Born and raised"
        LIVED = "lived", "Lived / schooled"
        OTHER = "other", "Other"

    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    known_for = models.CharField(max_length=200)
    short_bio = models.TextField()
    connection = models.CharField(max_length=20, choices=Connection.choices)
    connection_note = models.CharField(max_length=240, blank=True, default="")
    years = models.CharField(max_length=40, blank=True, default="")
    photo_data = models.BinaryField(null=True, blank=True)
    photo_content_type = models.CharField(max_length=40, blank=True, default="")
    photo_credit = models.CharField(max_length=200, blank=True, default="")
    photo_updated_at = models.DateTimeField(null=True, blank=True)
    is_published = models.BooleanField(default=False, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    sort_order = models.IntegerField(default=0)
    allow_under_threshold = models.BooleanField(
        default=False,
        help_text="Allow publishing an influencer below the 5k follower rule.",
    )
    override_reason = models.CharField(max_length=240, blank=True, default="")
    source_urls = models.TextField(blank=True, default="")
    editorial_note = models.TextField(blank=True, default="")
    seed_key = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        unique=True,
        help_text="Set by seed_culture_people so reruns stay idempotent.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "culture_people"
        ordering = ["sort_order", "name"]
        verbose_name = "person"
        verbose_name_plural = "people"
        indexes = [
            models.Index(fields=["is_published"]),
        ]

    def __str__(self) -> str:
        return self.name

    def _accounts_for_threshold(self):
        """Social accounts for the 5k check.

        Unsaved people have none. Always query the database so admin
        prefetch caches cannot hide inline deletes or count edits.
        """
        if self.pk is None:
            return []
        return list(
            PersonSocialAccount.objects.filter(person_id=self.pk).order_by(
                "sort_order", "platform", "id"
            )
        )

    def max_follower_count(self) -> int | None:
        counts = [
            a.follower_count
            for a in self._accounts_for_threshold()
            if a.follower_count is not None
        ]
        return max(counts) if counts else None

    def meets_influencer_threshold(self) -> bool:
        max_count = self.max_follower_count()
        return max_count is not None and max_count >= INFLUENCER_MIN_FOLLOWERS

    def follower_check_label(self) -> str:
        """Admin list column: OK / Below 5k / No count / n/a (famous)."""
        if self.category == self.Category.FAMOUS:
            return "n/a"
        max_count = self.max_follower_count()
        if max_count is None:
            return "No count"
        if max_count >= INFLUENCER_MIN_FOLLOWERS:
            return "OK"
        return "Below 5k"

    def publish_block_reason(self) -> str | None:
        """Return an error message if publishing should be refused, else None."""
        if self.category != self.Category.INFLUENCER:
            return None
        if self.allow_under_threshold:
            return None
        if self.meets_influencer_threshold():
            return None
        accounts = self._accounts_for_threshold()
        if not accounts:
            detail = "no social accounts on file"
        else:
            parts = []
            for account in accounts:
                if account.follower_count is None:
                    parts.append(f"{account.get_platform_display()}: no count")
                else:
                    parts.append(
                        f"{account.get_platform_display()}: {account.follower_count:,}"
                    )
            detail = "; ".join(parts)
        return (
            f"Influencers need at least {INFLUENCER_MIN_FOLLOWERS:,} followers "
            f"on one platform (or tick allow under threshold). On file: {detail}."
        )

    def clean(self):
        super().clean()
        # Admin change forms set this: inlines are not saved yet, so the
        # 5k check runs on the inline formset and again in save_related.
        if getattr(self, "_defer_publish_guard", False):
            return
        if self.is_published:
            reason = self.publish_block_reason()
            if reason:
                raise ValidationError({"is_published": reason})

    def save(self, *args, **kwargs):
        was_published = False
        if self.pk:
            was_published = (
                Person.objects.filter(pk=self.pk)
                .values_list("is_published", flat=True)
                .first()
                or False
            )
        stamp_published_at(self, was_published=was_published)
        if self.seed_key == "":
            self.seed_key = None
        super().save(*args, **kwargs)


class PersonSocialAccount(models.Model):
    """One social / web account for a Person."""

    class Platform(models.TextChoices):
        TIKTOK = "tiktok", "TikTok"
        INSTAGRAM = "instagram", "Instagram"
        YOUTUBE = "youtube", "YouTube"
        X = "x", "X"
        FACEBOOK = "facebook", "Facebook"
        TWITCH = "twitch", "Twitch"
        THREADS = "threads", "Threads"
        WEBSITE = "website", "Website"
        OTHER = "other", "Other"

    person = models.ForeignKey(
        Person,
        on_delete=models.CASCADE,
        related_name="social_accounts",
    )
    platform = models.CharField(max_length=20, choices=Platform.choices)
    handle = models.CharField(max_length=120, blank=True, default="")
    url = models.URLField()
    follower_count = models.PositiveIntegerField(null=True, blank=True)
    follower_count_as_of = models.DateField(null=True, blank=True)
    sort_order = models.IntegerField(default=0)

    class Meta:
        db_table = "culture_person_social_accounts"
        ordering = ["sort_order", "platform", "id"]
        verbose_name = "social account"
        verbose_name_plural = "social accounts"
        constraints = [
            models.UniqueConstraint(
                fields=["person", "platform", "handle"],
                name="culture_social_person_platform_handle_uniq",
            ),
        ]

    def __str__(self) -> str:
        label = self.handle or self.url
        return f"{self.get_platform_display()}: {label}"

    def clean(self):
        super().clean()
        if self.follower_count is not None and self.follower_count_as_of is None:
            raise ValidationError(
                {
                    "follower_count_as_of": (
                        "Set the as-of date when a follower count is recorded."
                    )
                }
            )
