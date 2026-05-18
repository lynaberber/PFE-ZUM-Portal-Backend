import calendar
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from authentication.models import User
from exit.models import Exit
from exit.utils import close_expired_pending_exits, set_user_exit_balance


class Command(BaseCommand):
    help = "Close expired pending exits and reset exit balance on the last day of the month."

    def handle(self, *args, **kwargs):
        local_now = timezone.localtime(timezone.now())
        today = local_now.date()
        last_day = calendar.monthrange(today.year, today.month)[1]

        if today.day != last_day:
            self.stdout.write("Not the last day of the month, skipping.")
            return

        closed = close_expired_pending_exits(Exit.objects.filter(status="Pending"))

        reset_count = 0
        for user in User.objects.all():
            set_user_exit_balance(user, Decimal("0"))
            reset_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Closed {closed} expired pending exit(s) and reset {reset_count} user balance(s) to 0."
            )
        )
