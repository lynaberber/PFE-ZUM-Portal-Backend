from datetime import timedelta

from django.utils import timezone


def calculate_business_days(start_date, end_date, half_day=False):
    """
    FDD Rule:
    - Working week: Monday → Friday
    - Saturday & Sunday are excluded
    - Return date (end_date) is NOT counted
    - If half_day=True → always returns 0.5 regardless of date range

    Called from:
      views.py → LeaveRequestView.post()   (3 args: start, end, half_day)
      views.py → LeaveUpdateView.update()  (3 args: start, end, half_day)
      serializers.py → CreateLeaveSerializer.validate() (2 args: start, end)
    """
    if half_day:
        return 0.5

    if not start_date or not end_date:
        return 0.0

    if end_date < start_date:
        return 0.0

    count = 0
    current = start_date

    # Return date is excluded — loop while current < end_date
    while current < end_date:
        if current.weekday() < 5:   # Monday=0 ... Friday=4
            count += 1
        current += timedelta(days=1)

    return float(count)


def close_expired_pending_leaves(queryset=None):
    """
    Mark leaves as Closed when their end date has arrived or passed,
    regardless of their current status.
    """
    from leave.models import Leave

    today = timezone.localdate()
    leaves = queryset if queryset is not None else Leave.objects.all()
    updated = 0

    for leave in leaves:
        if leave.leave_end <= today and leave.status != "Closed":
            leave.status = "Closed"
            leave.save(update_fields=["status"])
            updated += 1

    return updated
