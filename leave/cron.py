from django.utils import timezone
from decimal import Decimal
from authentication.models import User
from django.db import transaction


MONTHLY_LEAVE_GAIN = Decimal("1.83")


def monthly_leave_accrual():
    """
    Adds 1.83 leave days to every active user.
    Runs once per month via django_crontab.
    """

    users = User.objects.filter(status="Active")

    with transaction.atomic():
        for user in users:
            user.leave_balance += MONTHLY_LEAVE_GAIN
            user.save(update_fields=["leave_balance"])

    print("✅ Monthly leave accrual executed successfully")