# exit/models.py
from django.db import models, transaction
from authentication.models import User
from decimal import Decimal
from django.core.exceptions import ValidationError
from datetime import date

from .utils import get_user_exit_balance, set_user_exit_balance, is_exit_period_started, is_past_datetime


# =====================================================
# EXIT SETTINGS
# =====================================================

class ExitSettings(models.Model):
    """
    Single source of truth for all exit authorization rules.
    Every validation and quota check reads directly from this model —
    nothing is hardcoded elsewhere.

    UI Tab: Exit Authorizations → Exit Authorization Constraints
    """

    name = models.CharField(max_length=255, unique=True, default="Default Exit Settings")

    # ── Quota / Duration ──────────────────────────────────────────────────────
    # Monthly quota in hours (UI shows "hours/month", default 4h)
    monthlyQuota = models.FloatField(default=4.0)

    # Minimum duration per exit in minutes (default 15 min)
    minDurationPerExit = models.FloatField(default=15.0)

    # Maximum duration per exit in hours (default 2h)
    maxDurationPerExit = models.FloatField(default=2.0)

    # ── Approvers ─────────────────────────────────────────────────────────────
    firstApprover  = models.CharField(max_length=100, default="PM/SM")
    secondApprover = models.CharField(max_length=100, default="Talent Manager")
    finalApprover  = models.CharField(max_length=100, default="Resource Manager")

    # ── Behaviour flags ───────────────────────────────────────────────────────
    requiredReason = models.CharField(
        max_length=50,
        choices=[
            ("Yes - Mandatory", "Yes - Mandatory"),
            ("No - Optional",   "No - Optional"),
        ],
        default="Yes - Mandatory",
    )

    autoDeclineOnQuotaExceeded = models.CharField(
        max_length=50,
        choices=[
            ("Yes - Automatic decline", "Yes - Automatic decline"),
            ("No - Manual review",      "No - Manual review"),
        ],
        default="Yes - Automatic decline",
    )

    rolloverUnusedHours = models.CharField(
        max_length=50,
        choices=[
            ("Yes - Rollover",     "Yes - Rollover"),
            ("No - Reset monthly", "No - Reset monthly"),
        ],
        default="No - Reset monthly",
    )

    isActive = models.BooleanField(default=True)

    class Meta:
        db_table = "settings_exit"
        ordering = ["name"]

    def __str__(self):
        return self.name

    # ── Helpers ───────────────────────────────────────────────────────────────

    @property
    def is_reason_required(self):
        return self.requiredReason == "Yes - Mandatory"

    @property
    def weeklyQuota(self):
        return self.monthlyQuota

    @weeklyQuota.setter
    def weeklyQuota(self, value):
        self.monthlyQuota = value

    @property
    def auto_decline_enabled(self):
        return self.autoDeclineOnQuotaExceeded == "Yes - Automatic decline"

    @property
    def rollover_enabled(self):
        return self.rolloverUnusedHours == "Yes - Rollover"

    @property
    def min_duration_hours(self):
        """Converts minDurationPerExit (minutes) → hours for balance comparison."""
        return self.minDurationPerExit / 60.0

    @property
    def max_duration_hours(self):
        """maxDurationPerExit is already in hours."""
        return self.maxDurationPerExit


# =====================================================
# EXIT REQUEST
# =====================================================

class Exit(models.Model):

    STATUS = (
        ('Draft',     'Draft'),
        ('Pending',   'Pending'),
        ('Approved',  'Approved'),
        ('Declined',  'Declined'),
        ('Cancelled', 'Cancelled'),
        ('Closed',    'Closed'),
    )

    exit_id = models.CharField(max_length=20, unique=True, blank=True)

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="exits"
    )
    settings = models.ForeignKey(
        ExitSettings, on_delete=models.SET_NULL, null=True, blank=True
    )

    exit_date       = models.DateField()
    exit_start_time = models.TimeField()
    exit_end_time   = models.TimeField()

    duration_hours = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))

    reason                 = models.TextField(blank=True, default="")
    additional_information = models.TextField(blank=True, null=True)

    balance_deducted = models.BooleanField(default=False)
    hours_deducted   = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))

    status = models.CharField(max_length=20, choices=STATUS, default="Draft")

    created_at   = models.DateTimeField(auto_now_add=True)
    submitted_on = models.DateTimeField(null=True, blank=True)
    cancelled_on = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.exit_id} — {self.user} [{self.status}]"

    @property
    def application_date(self):
        return self.created_at

    @property
    def effective_status(self):
        """
        Retourne 'Closed' si le end_time est dépassé pour tout statut sauf Draft,
        sinon le statut réel. Utile pour l'affichage sans modifier la base.
        """
        if self.status not in ("Draft", "Closed") and is_past_datetime(self.exit_date, self.exit_end_time):
            return "Closed"
        return self.status

    def generate_exit_id(self):
        year   = self.exit_date.year if self.exit_date else date.today().year
        prefix = f"EX-{year}-"

        last = (
            Exit.objects
            .filter(exit_id__startswith=prefix)
            .order_by("-exit_id")
            .first()
        )

        if last and last.exit_id:
            try:
                last_num = int(last.exit_id.split("-")[-1])
            except (ValueError, IndexError):
                last_num = 0
        else:
            last_num = 0

        return f"{prefix}{str(last_num + 1).zfill(4)}"

    def clean(self):
        if self.pk and self.status == "Draft":
            return
        if self.exit_end_time <= self.exit_start_time:
            raise ValidationError("Exit end time must be after start time.")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            # ── VÉRIFICATION AUTO: → Closed si end_time atteint (sauf Draft) ───────
            # Guard: skip auto-close on partial saves (update_fields) so that
            # balance bookkeeping calls (update_fields=["balance_deducted", ...])
            # never trigger an unintended status transition.
            # Applies to ALL statuses except Draft and Closed itself.
            update_fields = kwargs.get("update_fields")
            is_partial_save = update_fields is not None

            if not is_partial_save and self.status not in ("Draft", "Closed"):
                if is_past_datetime(self.exit_date, self.exit_end_time):
                    self.status = "Closed"

            is_new = self.pk is None

            if is_new:
                if not self.exit_id:
                    self.exit_id = self.generate_exit_id()
                self.clean()

            old_status = None
            if self.pk:
                old_status = Exit.objects.get(pk=self.pk).status

            super().save(*args, **kwargs)

            user         = self.user
            hours        = Decimal(str(self.duration_hours))
            exit_balance = get_user_exit_balance(user)

            # ── APPROVED → DEDUCT exit balance ────────────────────────────────
            if (
                self.status == "Approved"
                and not self.balance_deducted
                and old_status != "Approved"
            ):
                new_balance = exit_balance - hours
                if new_balance < Decimal("0"):
                    new_balance = Decimal("0")

                set_user_exit_balance(user, new_balance)
                self.hours_deducted   = hours
                self.balance_deducted = True
                super().save(update_fields=["balance_deducted", "hours_deducted"])

                # ── AUTO-REVERT PENDING → DRAFT if balance now insufficient ──────
                # After deduction, check every other Pending exit for this user.
                # We process them oldest-first (submitted_on) so earlier submissions
                # keep priority. A running "virtual balance" tracks what would be
                # left after each request; any request that can no longer be covered
                # is reverted to Draft and its approval chain is wiped clean so the
                # employee can edit and re-submit once they have enough balance.
                remaining = get_user_exit_balance(user)

                pending_others = (
                    Exit.objects
                    .filter(user=user, status="Pending")
                    .exclude(pk=self.pk)
                    .order_by("submitted_on", "pk")   # oldest submission = highest priority
                )

                for pending_exit in pending_others:
                    cost = Decimal(str(pending_exit.duration_hours))

                    if remaining >= cost:
                        # Still affordable — keep it Pending, reduce virtual pool.
                        remaining -= cost
                    else:
                        # Balance insufficient → revert to Draft without triggering
                        # Exit.save() (use queryset update to stay out of the signal
                        # chain and avoid recursive balance logic).
                        Exit.objects.filter(pk=pending_exit.pk).update(
                            status="Draft",
                            submitted_on=None,
                        )
                        # Wipe the approval chain so a clean chain is built on re-submit.
                        ExitApprover.objects.filter(exit_id=pending_exit.pk).delete()

            # ── REFUND — Approved → Declined / Cancelled / Pending / Closed ────
            elif (
                old_status == "Approved"
                and self.status in ["Declined", "Cancelled", "Pending"]
                and self.balance_deducted
            ):
                refund = Decimal(str(self.hours_deducted))
                set_user_exit_balance(user, exit_balance + refund)
                self.hours_deducted   = Decimal("0")
                self.balance_deducted = False
                super().save(update_fields=["balance_deducted", "hours_deducted"])


# =====================================================
# EXIT APPROVERS
# =====================================================

class ExitApprover(models.Model):
    """
    Sequential (and parallel within the same order level) approval chain.
    Logic is IDENTICAL to LeaveApprover with one difference:
    Exit has only 2 approval steps (firstApprover + secondApprover),
    whereas Leave has 3 (first + second + final).

    Approval flow:
      - Multiple approvers can share the same `order` (parallel group).
      - ALL approvers at the current order level must approve before the
        next level is activated.
      - ONE decline at any level immediately declines the whole exit request
        and deactivates all remaining approvers.
      - When all levels are done → exit.status = "Approved".

    Visibility for the approver list (GET /exit/approvers/):
      - "Waiting"  → not shown (not their turn yet)
      - "Pending"  → active row, approver can act
      - "Approved" → shown in history (greyed out, no actions)
      - "Declined" → shown in history (greyed out, no actions)
    """

    STATUS = (
        ('Waiting',  'Waiting'),
        ('Pending',  'Pending'),
        ('Approved', 'Approved'),
        ('Declined', 'Declined'),
    )

    exit = models.ForeignKey(
        Exit, related_name="approvers", on_delete=models.CASCADE
    )
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="exit_approvals"
    )

    role  = models.CharField(max_length=100)
    order = models.PositiveIntegerField()

    approved      = models.CharField(max_length=20, choices=STATUS, default="Waiting")
    decision      = models.CharField(max_length=255, blank=True, null=True)
    decision_date = models.DateTimeField(null=True, blank=True)
    is_active     = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return f"{self.user} — {self.exit.exit_id} [{self.approved}]"

    def save(self, *args, **kwargs):
        with transaction.atomic():
            old_status = None

            if self.pk:
                # Guard only on UPDATES — prevents acting when not Pending.
                # On CREATE (pk is None) we skip the guard so the chain can
                # be built freely by SubmitExitView.
                old_status = ExitApprover.objects.get(pk=self.pk).approved

                if self.approved in ("Approved", "Declined"):
                    if old_status not in ("Pending",):
                        raise ValidationError("This approver is not active yet.")

            super().save(*args, **kwargs)

            # ── DECLINED → immediate exit rejection ───────────────────────────
            # Any single decline = whole exit request declined immediately.
            # All other approvers are deactivated.
            if self.approved == "Declined":
                exit_req        = self.exit
                exit_req.status = "Declined"
                exit_req.save()
                # Deactivate ALL remaining approvers (this approver excluded
                # but that's fine — it's already saved as Declined).
                self.exit.approvers.exclude(pk=self.pk).update(is_active=False)
                return

            # ── APPROVED → check parallel group, then advance chain ───────────
            if self.approved == "Approved" and old_status != "Approved":
                current_order = self.order

                # Are there still active approvers at this level who have NOT approved?
                still_waiting = self.exit.approvers.filter(
                    order=current_order,
                    is_active=True,
                ).exclude(approved="Approved").exists()

                if still_waiting:
                    # Other parallel approvers at this level haven't decided yet.
                    return

                # All approvers at this level have approved.
                # Find the next order level (Waiting + active).
                next_order = (
                    self.exit.approvers
                    .filter(order__gt=current_order, approved="Waiting", is_active=True)
                    .order_by("order")
                    .values_list("order", flat=True)
                    .first()
                )

                if next_order is not None:
                    # Activate ALL approvers at the next level simultaneously
                    # (parallel group — identical to Leave).
                    self.exit.approvers.filter(
                        order=next_order,
                        approved="Waiting",
                        is_active=True,
                    ).update(approved="Pending")
                else:
                    # No more levels → exit is fully Approved.
                    exit_req        = self.exit
                    exit_req.status = "Approved"
                    exit_req.save()
