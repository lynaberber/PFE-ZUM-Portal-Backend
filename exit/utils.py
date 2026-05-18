from datetime import datetime, date
from decimal import Decimal
from django.core.exceptions import FieldDoesNotExist


def calculate_exit_duration_hours(start_time, end_time):
    """
    Calculates the duration of an exit in hours from two time objects.

    Returns a float, e.g.:
      15 min  → 0.25
      30 min  → 0.5
      1h      → 1.0
      2h      → 2.0
    """
    if not start_time or not end_time:
        return 0.0

    start_minutes = start_time.hour * 60 + start_time.minute
    end_minutes   = end_time.hour   * 60 + end_time.minute

    if end_minutes <= start_minutes:
        return 0.0

    diff_minutes = end_minutes - start_minutes
    return round(diff_minutes / 60.0, 4)


def is_current_month(exit_date):
    """
    Returns True if exit_date is within the current calendar month.
    """
    today = date.today()
    return exit_date.year == today.year and exit_date.month == today.month


def get_user_exit_balance(user):
    """
    Exit balance source of truth.
    Reads `exit_balance` first, falls back to `exitamount` for compatibility.
    """
    balance = getattr(user, "exit_balance", None)
    if balance is None:
        balance = getattr(user, "exitamount", 0)
    return Decimal(str(balance if balance is not None else 0))


def set_user_exit_balance(user, balance):
    """
    Persist exit balance on the User record.

    FIX: Uses Django's _meta.get_field() to check whether each balance field
    actually exists as a DB column before adding it to update_fields.
    - `hasattr` is unreliable (Python attributes can be set on any object).
    - Passing a non-existent field to update_fields raises ValueError → 500.
    This approach raises FieldDoesNotExist (caught) instead, making it safe
    regardless of which migration state the User model is in.
    """
   

    normalized = Decimal(str(balance)).quantize(Decimal("0.01"))
    update_fields = []

    # exit_balance — newer field (may not exist in older schemas)
    try:
        user._meta.get_field("exit_balance")
        user.exit_balance = normalized
        update_fields.append("exit_balance")
    except FieldDoesNotExist:
        pass

    # exitamount — legacy field kept for backward compatibility
    try:
        user._meta.get_field("exitamount")
        user.exitamount = float(normalized)
        update_fields.append("exitamount")
    except FieldDoesNotExist:
        pass

    if update_fields:
        user.save(update_fields=update_fields)
    else:
        # Neither field found — full save as absolute last resort
        user.save()


def is_past_datetime(exit_date, exit_end_time):
    """
    Returns True if the exit's end datetime (date + end_time) is in the past.
    Uses Django's active timezone to avoid offset drift such as closing
    requests one hour late.
    """
    from django.utils import timezone

    now_utc    = timezone.now()
    local_now  = timezone.localtime(now_utc)
    current_tz = timezone.get_current_timezone()

    naive_end = datetime.combine(exit_date, exit_end_time)

    if hasattr(current_tz, "localize"):
        exit_end_aware = current_tz.localize(naive_end)
    else:
        exit_end_aware = timezone.make_aware(naive_end, current_tz)

    return exit_end_aware <= local_now


def is_exit_period_started(exit_date, exit_start_time):
    """
    Returns True if the exit start datetime has already started or passed.

    FIX: We build the aware datetime using Django's current timezone
    (TIME_ZONE setting) via pytz / zoneinfo, NOT by recycling the tzinfo
    of `local_now`.  Recycling tzinfo from an already-localized datetime
    produces incorrect UTC offsets for DST transitions (pytz fold issue)
    and causes exits to be closed at the wrong time.

    The correct pattern is:
        1. Get the active Django timezone object.
        2. Localize the naive exit_start_dt in that same timezone.
        3. Compare two tz-aware datetimes.
    """
    from django.utils import timezone

    now_utc   = timezone.now()                         # always UTC-aware
    local_now = timezone.localtime(now_utc)            # converted to TIME_ZONE
    local_tz  = local_now.tzinfo                       # pytz / zoneinfo object

    naive_start = datetime.combine(exit_date, exit_start_time)

    # pytz exposes .localize(); zoneinfo / stdlib does not.
    if hasattr(local_tz, "localize"):
        exit_start_aware = local_tz.localize(naive_start)
    else:
        exit_start_aware = naive_start.replace(tzinfo=local_tz)

    return exit_start_aware <= local_now


def is_exit_date_past(exit_date):
    """
    Returns True if exit_date is strictly before today.
    """
    return exit_date < date.today()


def close_expired_pending_exits(queryset=None):
    """
    Mark exit requests as Closed once their end datetime (exit_date + exit_end_time)
    has been reached, for ALL non-Draft, non-Closed statuses
    (Pending, Approved, Declined, Cancelled).

    The queryset parameter is kept for backward compatibility with existing
    call sites in views.py but is intentionally ignored — this always runs
    on the full set of eligible exits.
    """
    from django.db.models import Q
    from django.utils import timezone
    from exit.models import Exit, ExitApprover

    local_now = timezone.localtime(timezone.now())
    today = local_now.date()
    current_time = local_now.time()

    expired_ids = list(
        Exit.objects
        .exclude(status__in=["Closed", "Draft"])
        .filter(
            Q(exit_date__lt=today)
            | Q(exit_date=today, exit_end_time__lte=current_time)
        )
        .values_list("pk", flat=True)
    )

    if not expired_ids:
        return 0

    updated = Exit.objects.filter(pk__in=expired_ids).update(status="Closed")
    ExitApprover.objects.filter(
        exit_id__in=expired_ids,
        approved__in=["Waiting", "Pending"],
    ).update(is_active=False)

    return updated
