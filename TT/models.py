from django.db import models
from authentication.models import User
from django.utils import timezone

# --- STATUSES (Track request progress) ---
DRAFT = 'Draft'
SUBMITTED = 'Submitted'
REJECTED = 'Rejected'
CLOSED = 'Closed'
REOPENED = 'Reopened'
CANCELED = 'Canceled'

STATUS_CHOICES = [
    (DRAFT, 'Draft'),         # User is preparing the request
    (SUBMITTED, 'Submitted'),   # Request sent and validated
    (REJECTED, 'Rejected'),     # Request rejected by manager
    (CLOSED, 'Closed'),         # Request closed
    (REOPENED, 'Reopened'),     # Request reopened by manager
    (CANCELED, 'Canceled'),     # Request canceled by user
]

# --- MAIN MODEL (Database core) ---

class TT(models.Model):
    """
    Represents a Work Remotely request.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tts") # Who made the request?
    tt_start = models.DateField()                                               # Start date
    tt_end = models.DateField()                                                 # End date
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default=DRAFT) # Current state
    sequence_number = models.IntegerField(null=True, blank=True)
    dates_details = models.TextField(null=True, blank=True) # JSON format: [{"date": "...", "day_type": "..."}, ...]
    # Additional details
    remote_type = models.CharField(max_length=50, default='Regular')              # Regular or Emergency
    day_type = models.CharField(max_length=50, default='Full Day')               # Full Day, Morning, or Afternoon
    number_of_days = models.FloatField(default=0)                               # Calculated day count
    reason = models.CharField(max_length=500, null=True, blank=True)            # Reason for emergency
    notes = models.TextField(null=True, blank=True)                             # Additional notes
    
    # Technical tracking dates
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    reopened_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    
    # Manager soft delete
    hidden_by_manager = models.BooleanField(default=False)
    
    # Manager comment
    manager_comment = models.TextField(null=True, blank=True) # Reason for rejection or reopening

    def __str__(self):
        # Admin display
        return f"{self.user.email} - {self.tt_start} ({self.status})"

    def save(self, *args, **kwargs):
        """
        Executed automatically on every save.
        """
        # Automatic timestamp for status changes handled in View for more precision, 
        # but kept here for basic synchronization.
        if self.status == REJECTED and not self.rejected_at:
            self.rejected_at = timezone.now()

        super(TT, self).save(*args, **kwargs)


# --- SETTINGS MODEL ---

class WorkRemoteSettings(models.Model):
    """
    Stores global rules (e.g., weekly limit).
    """
    ROLLOVER_CHOICES = [
        ('No Rollover', 'No Rollover'),
        ('Current Month Only', 'Current Month Only'),
        ('Carry to Next Month', 'Carry to Next Month'),
        ('Quarterly Rollover', 'Quarterly Rollover'),
    ]

    DAY_CHOICES = [
        ('Monday', 'Monday'),
        ('Tuesday', 'Tuesday'),
        ('Wednesday', 'Wednesday'),
        ('Thursday', 'Thursday'),
        ('Friday', 'Friday'),
    ]

    default_days_per_week = models.IntegerField(default=2)
    rollover_policy = models.CharField(max_length=50, choices=ROLLOVER_CHOICES, default='Current Month Only')
    max_consecutive_days = models.IntegerField(default=5)
    submission_deadline_day = models.CharField(max_length=20, choices=DAY_CHOICES, default='Thursday')
    submission_deadline_time = models.TimeField(default='23:59:00')
    emergency_wr_deadline = models.TimeField(default='08:00:00')
    require_reason_emergency = models.BooleanField(default=True)
    allow_future_usage = models.CharField(max_length=100, default='No - Cannot use future days')
    
    # Ramadan settings
    enable_ramadan_calendar = models.BooleanField(default=False)
    ramadan_days_per_week = models.IntegerField(default=5)
    ramadan_start_date = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = "Work Remote Settings"


class WRSequence(models.Model):
    """
    Global WR sequence counter per calendar year.
    """
    year = models.IntegerField(unique=True)
    last_number = models.IntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "WR Sequence"
        verbose_name_plural = "WR Sequences"


class WRUserSequence(models.Model):
    """
    Per-user WR sequence counter per calendar year.
    Used to generate WR IDs that are separated per logged-in user.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="wr_sequences")
    year = models.IntegerField()
    last_number = models.IntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "year")
        verbose_name = "WR User Sequence"
        verbose_name_plural = "WR User Sequences"


class WRBalanceSnapshot(models.Model):
    """
    Cached WR balance per user.
    Refreshed by scheduled jobs and status transitions.
    """
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="wr_balance_snapshot")
    balance = models.FloatField(default=0.0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "WR Balance Snapshot"
        verbose_name_plural = "WR Balance Snapshots"


# --- UTILITY FUNCTIONS ---

def count_complete_weeks(joining_date, today):
    """
    Counts the number of complete ISO weeks between two dates.
    """
    from datetime import timedelta
    start_monday = joining_date - timedelta(days=joining_date.weekday())
    today_monday = today - timedelta(days=today.weekday())
    delta = today_monday - start_monday
    return max(0, delta.days // 7)


def get_available_balance(user, target_date=None):
    """
    Calculates the user's accumulated WR balance (bank system).
    """
    from django.db.models import Sum
    from datetime import datetime
    
    if user.role and user.role.name in ['Admin', 'Resource Manager']:
        return 0

    wr_settings = WorkRemoteSettings.objects.first()
    if not wr_settings:
        wr_settings = WorkRemoteSettings.objects.create()

    # Base parameters
    tt_per_week = float(user.ttamount if user.ttamount is not None else 2.0)
    today = target_date or timezone.now().date()

    # --- RULE: Policy-based Reference Date Calculation ---
    policy = wr_settings.rollover_policy or 'Current Month Only'
    
    if policy in ['No Rollover', 'Current Month Only']:
        calc_start = today.replace(day=1)
    elif policy == 'Quarterly Rollover':
        quarter_start_month = ((today.month - 1) // 3) * 3 + 1
        calc_start = today.replace(month=quarter_start_month, day=1)
    elif policy == 'Carry to Next Month':
        calc_start = datetime(2000, 1, 1).date()
    else:
        calc_start = today.replace(day=1)

    initial_ref = user.last_wr_reset or (user.joining_date.date() if hasattr(user.joining_date, 'date') else user.joining_date)
    reference = max(calc_start, initial_ref)

    if today < reference:
        return 0.0

    weeks = count_complete_weeks(reference, today)
    total_earned = (weeks + 1) * tt_per_week

    # A reopened request is sent back to employee for rework and should
    # not consume balance until it is submitted again.
    days_used = TT.objects.filter(
        user=user,
        status__in=['Submitted', 'Closed'],
        tt_start__gte=reference
    ).aggregate(total=Sum('number_of_days'))['total'] or 0.0

    balance = total_earned - float(days_used)
    return round(max(0.0, balance), 2)


def refresh_wr_balance_snapshot(user, target_date=None):
    """
    Recompute and persist WR balance snapshot for one user.
    """
    balance = get_available_balance(user, target_date=target_date)
    snapshot, _ = WRBalanceSnapshot.objects.update_or_create(
        user=user,
        defaults={"balance": balance}
    )
    return snapshot