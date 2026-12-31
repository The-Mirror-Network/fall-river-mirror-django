"""Send this week's headlines to each confirmed mailing-list reader."""

from django.core.management.base import BaseCommand

from api.mailing import send_weekly


class Command(BaseCommand):
    help = "Email one weekly note to each subscribed reader."

    def handle(self, *args, **options):
        result = send_weekly()
        self.stdout.write(
            f"sent={result['sent']} failed={result['failed']} reason={result['reason']}"
        )
