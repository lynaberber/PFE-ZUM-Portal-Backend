from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from authentication.models import User
from exit.models import ExitSettings
from exit.utils import get_user_exit_balance, set_user_exit_balance


class Command(BaseCommand):
    help = "Add monthly exit balance to all users on the first day of the month."

    def handle(self, *args, **kwargs):
        today = timezone.localtime(timezone.now()).date()
        if today.day != 1:
            self.stdout.write("Not the first day of the month, skipping.")
            return

        settings = ExitSettings.objects.filter(isActive=True).first()
        monthly_credit = Decimal(str(settings.weeklyQuota if settings else 4))

        updated = 0
        for user in User.objects.all():
            set_user_exit_balance(user, get_user_exit_balance(user) + monthly_credit)
            updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Added {monthly_credit}h of exit balance to {updated} users."
            )
        )
