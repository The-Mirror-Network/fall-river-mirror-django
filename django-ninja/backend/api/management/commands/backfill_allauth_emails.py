"""Backfill existing Users into allauth EmailAddress."""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from allauth.account.models import EmailAddress

User = get_user_model()


class Command(BaseCommand):
    help = "Backfill existing Users with emails into allauth EmailAddress table"

    def handle(self, *args, **options):
        users_with_email = User.objects.exclude(email="").exclude(email__isnull=True)
        created_count = 0
        skipped_count = 0

        for user in users_with_email:
            # Check if EmailAddress already exists
            if EmailAddress.objects.filter(user=user, email__iexact=user.email).exists():
                skipped_count += 1
                continue

            # Create EmailAddress
            # Staff/superusers → verified; regular readers → unverified
            verified = user.is_staff or user.is_superuser
            EmailAddress.objects.create(
                user=user,
                email=user.email.lower(),
                verified=verified,
                primary=True,
            )
            created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Backfill complete: {created_count} created, {skipped_count} skipped"
            )
        )
