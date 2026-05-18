from django.core.management.base import BaseCommand
from django.utils import timezone

from TT.models import TT, CLOSED, REOPENED, SUBMITTED, refresh_wr_balance_snapshot
from authentication.models import User


class Command(BaseCommand):
    help = "Refresh WR balance snapshots for all users and close expired WR plans."

    def handle(self, *args, **options):
        now = timezone.now()
        today = now.date()

        expired = TT.objects.filter(
            status__in=[SUBMITTED, REOPENED],
            tt_end__lt=today
        )
        expired_count = expired.count()
        if expired_count:
            expired.update(status=CLOSED, closed_at=now)

        users = User.objects.all()
        refreshed = 0
        for user in users:
            refresh_wr_balance_snapshot(user)
            refreshed += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"WR snapshots refreshed for {refreshed} users. "
                f"Expired plans closed: {expired_count}."
            )
        )
