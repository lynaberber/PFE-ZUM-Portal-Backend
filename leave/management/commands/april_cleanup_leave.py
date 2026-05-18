from django.core.management.base import BaseCommand
from authentication.models import User
from decimal import Decimal
from django.utils import timezone


class Command(BaseCommand):
    help = "Cleanup old leave balances on April 1st"

    def handle(self, *args, **kwargs):

        today = timezone.now().date()

        # SAFETY → run ONLY April 1
        if not (today.month == 4 and today.day == 1):
            self.stdout.write("Not April 1st — skipped.")
            return

        MAX_ALLOWED = Decimal("5.49")  # 1.83 * 3 months

        users = User.objects.all()
        updated = 0

        for user in users:

            balance = Decimal(str(user.leave_balance))

            # YOUR BUSINESS IDEA EXACTLY
            if balance > MAX_ALLOWED:
                user.leave_balance = MAX_ALLOWED
                user.save(update_fields=["leave_balance"])
                updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"April cleanup finished. Updated {updated} users."
            )
        )