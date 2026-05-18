from django.core.management.base import BaseCommand
from authentication.models import User
from decimal import Decimal
from django.db import transaction
from django.utils import timezone


class Command(BaseCommand):
    help = "Add monthly leave balance (1.83 days) to all users"

    def handle(self, *args, **kwargs):

        today = timezone.now().date()

        # SAFETY → runs only first day of month
        if today.day != 1:
            self.stdout.write("Not first day of month — skipped.")
            return

        with transaction.atomic():

            users = User.objects.all()

            for user in users:
                user.leave_balance = (
                    Decimal(str(user.leave_balance)) + Decimal("1.83")
                )
                user.save(update_fields=["leave_balance"])

        self.stdout.write(
            self.style.SUCCESS("Monthly leave (1.83) added successfully ✅")
        )