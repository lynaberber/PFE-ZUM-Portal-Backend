from django.core.management.base import BaseCommand

from exit.utils import close_expired_pending_exits


class Command(BaseCommand):
    help = "Close exit requests whose end time has been reached."

    def handle(self, *args, **kwargs):
        closed = close_expired_pending_exits()
        self.stdout.write(
            self.style.SUCCESS(f"Closed {closed} expired exit request(s).")
        )
