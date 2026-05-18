from django.db import models, transaction
from authentication.models import User
from decimal import Decimal
from django.core.exceptions import ValidationError
from datetime import date, timedelta
from django.utils import timezone


# =====================================================
# LEAVE SETTINGS
# =====================================================

class LeaveType(models.Model):

    name = models.CharField(max_length=255, unique=True)

    minDays = models.FloatField()
    maxDays = models.FloatField()

    firstApprover  = models.CharField(max_length=100)
    secondApprover = models.CharField(max_length=100)
    finalApprover  = models.CharField(max_length=100, default="Resource Manager")

    noticePeriod = models.FloatField()
    deadlineTime = models.TimeField(null=True, blank=True)

    isActive = models.BooleanField(default=True)

    class Meta:
        db_table = "settings_leaves"
        ordering = ["name"]

    def __str__(self):
        return self.name


# =====================================================
# LEAVE
# =====================================================

class Leave(models.Model):

    STATUS = (
        ('Draft',     'Draft'),      # ✅ FDD UC1/UC5 — saved but not submitted
        ('Pending',   'Pending'),    # submitted → awaiting approval
        ('Approved',  'Approved'),
        ('Declined',  'Declined'),
        ('Cancelled', 'Cancelled'),  # ✅ FDD UC4 — cancelled by requestor
        ('Reopened', 'Reopened'),      # reopened by TM/Admin — employee can edit & resubmit
        ('Closed', 'Closed'),
    )

    DURATION_CHOICES = (
        ('Morning', 'Morning'),
        ('Evening', 'Evening'),
    )

    # ── identifiers ───────────────────────────────────────────────────────────
    # ✅ FDD: "Leave Request ID — Auto-generated ID after Request creation"
    # Format: LR-YYYY-NNNN — increments and never reuses deleted IDs
    leave_id = models.CharField(max_length=20, unique=True, blank=True)

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="leaves"
    )
    type = models.ForeignKey(LeaveType, on_delete=models.CASCADE)

    # ── dates ─────────────────────────────────────────────────────────────────
    # FDD: "Departure Date" = leave_start / "Return Date" = leave_end
    leave_start = models.DateField()
    leave_end   = models.DateField()

    # ✅ FDD: "Calculated field — Eliminating non-working days incl. Return Date"
    # Set automatically in view. User never inputs this.
    number_of_days = models.DecimalField(max_digits=5, decimal_places=2)

    # ── half day ──────────────────────────────────────────────────────────────
    # ✅ FDD: "Half Day Leave checkbox" + "Duration dropdown (Morning/Evening)"
    half_day = models.BooleanField(default=False)
    duration = models.CharField(
        max_length=10, choices=DURATION_CHOICES, blank=True, null=True
    )

    # ── custom duration ───────────────────────────────────────────────────────
    # Optional precise duration in days (e.g. 1.75, 0.25, 2.5).
    # 1 working day = 8 hours. Accepted in days or hours (converted on input).
    # When provided: number_of_days = custom_duration (must be ≤ auto_calculated_days).
    # When null: number_of_days = auto_calculated_days (standard behaviour unchanged).
    custom_duration = models.FloatField(null=True, blank=True)

    # ── balance flags ─────────────────────────────────────────────────────────
    use_recovery_balance    = models.BooleanField(default=False)
    balance_deducted        = models.BooleanField(default=False)
    # ✅ FIX: stores exactly how many days were taken from recovery on approval
    # so the refund on cancellation can restore the correct bucket
    recovery_days_deducted  = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))

    # ── text fields ───────────────────────────────────────────────────────────
    # ✅ FDD: "Reason — mandatory only if Emergency leave type is selected"
    reason = models.TextField(blank=True, default="")
    # ✅ FDD: "Additional Information — optional"
    additional_information = models.TextField(blank=True, null=True)

    # ── status / timestamps ───────────────────────────────────────────────────
    status = models.CharField(max_length=20, choices=STATUS, default="Draft")

    # ✅ FDD: "Application Date — the creation date of the leave request"
    created_at = models.DateTimeField(auto_now_add=True)

    # ✅ FDD: "Submitted on — once user executes Submit command"
    submitted_on = models.DateTimeField(null=True, blank=True)

    # ✅ FDD: "Cancelled On — once user executes Cancel command"
    cancelled_on = models.DateTimeField(null=True, blank=True)

    # Reopened On — set by TM/Admin when they reopen a Declined/Cancelled/Approved leave
    reopened_on   = models.DateTimeField(null=True, blank=True)
    reopen_reason = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.leave_id} — {self.user} [{self.status}]"

    # ── computed properties ───────────────────────────────────────────────────

    @property
    def recovery_flag(self):
        """
        ✅ FDD: green if Recovery Balance is checked and used, grey if not.
        """
        return "green" if self.use_recovery_balance else "grey"

    @property
    def application_date(self):
        """✅ FDD alias: application_date = created_at"""
        return self.created_at

    @property
    def effective_status(self):
        """
        Returns Closed in API responses once the leave period has ended.
        """
        if self.leave_end <= timezone.localdate() and self.status != "Closed":
            return "Closed"
        return self.status

    # ── leave_id generation ───────────────────────────────────────────────────

    def generate_leave_id(self):
        """
        ✅ FDD UC5: "The LR ID should be incremented, not replaced."
        Uses the last stored ID for the year to avoid reuse after deletions.
        """
        year   = self.leave_start.year if self.leave_start else date.today().year
        prefix = f"LR-{year}-"

        last = (
            Leave.objects
            .filter(leave_id__startswith=prefix)
            .order_by("-leave_id")
            .first()   # ✅ FIX: .first() on -leave_id gives the HIGHEST existing ID
        )

        if last and last.leave_id:
            try:
                last_num = int(last.leave_id.split("-")[-1])
            except (ValueError, IndexError):
                last_num = 0
        else:
            last_num = 0

        return f"{prefix}{str(last_num + 1).zfill(4)}"

    # ── validation ────────────────────────────────────────────────────────────
    def clean(self):
        """
        Runs only on NEW leaves (pk is None).

        Checks:
          1. Date logic
          2. Overlap — cannot create if Approved leave exists on same dates
          3. Duplicate — cannot have Draft/Pending of same leave type
          4. Balance limit guard
        """

        # Allow free editing of Draft and Reopened requests
        if self.pk and self.status in ("Draft", "Reopened"):
            return

        # 1 — date sanity
        if self.leave_end < self.leave_start:
            raise ValidationError("End date cannot be before start date.")

        # emergency reason validation
        if "emergency" in self.type.name.lower() and not self.reason:
            raise ValidationError(
                "Reason is required for emergency leave."
            )

        # 2 — overlap with approved leave
        overlap = Leave.objects.filter(
            user=self.user,
            status="Approved",
            leave_start__lte=self.leave_end,
            leave_end__gte=self.leave_start,
        ).exists()

        if overlap:
            raise ValidationError(
                "You already have an approved leave during this period."
            )

        # 3 — duplicate draft/pending of same type
        duplicate = Leave.objects.filter(
            user=self.user,
            type=self.type,
            status="Pending",
        ).exclude(pk=self.pk).exists()

        if duplicate:
            raise ValidationError(
                "You already have a submitted (Pending) request for this leave type."
            )

        # NOTE: balance check is enforced at submit time (SubmitLeaveView),
        # where recovery_balance is properly accounted for and number_of_days is finalized.
        # We intentionally do NOT block leave creation here — users should be
        # able to save a Draft even at zero balance (FDD UC8: warn, not hard-block at create).

        if self.half_day and not self.duration:
            raise ValidationError(
                "Duration must be selected for half-day leave."
            )

        # ── custom_duration sanity (model level) ──────────────────────────────
        if self.custom_duration is not None:
            if self.custom_duration <= 0:
                raise ValidationError("Custom duration must be greater than 0.")
            if round(self.custom_duration % 0.25, 10) != 0:
                raise ValidationError("Custom duration must be a multiple of 0.25 (quarter-day increments).")
    

    # ── save ──────────────────────────────────────────────────────────────────

    def save(self, *args, **kwargs):

        with transaction.atomic():

            is_new = self.pk is None

            if is_new:
                if not self.leave_id:
                    self.leave_id = self.generate_leave_id()
                self.clean()

            old_status = None
            if self.pk:
                old_status = Leave.objects.get(pk=self.pk).status

            super().save(*args, **kwargs)

            # ── balance deduction on Approval ─────────────────────────────────
            user             = self.user
            days             = Decimal(str(self.number_of_days))
            leave_balance    = Decimal(str(user.leave_balance))
            recovery_balance = Decimal(str(user.recovery_balance))

            # APPROVED → DEDUCT
            if (
                self.status == "Approved"
                and not self.balance_deducted
                and old_status != "Approved"
            ):
                remaining_days         = days
                recovery_taken         = Decimal("0")

                # ✅ FDD: deduct from recovery first if checkbox checked
                if self.use_recovery_balance and recovery_balance > 0:
                    if recovery_balance >= remaining_days:
                        recovery_taken    = remaining_days
                        recovery_balance -= remaining_days
                        remaining_days    = Decimal("0")
                    else:
                        recovery_taken    = recovery_balance
                        remaining_days   -= recovery_balance
                        recovery_balance  = Decimal("0")

                new_leave_balance = leave_balance - remaining_days

                if new_leave_balance < Decimal("-3"):
                    raise ValidationError("Balance limit exceeded on approval.")

                user.recovery_balance = recovery_balance
                user.leave_balance    = new_leave_balance
                user.save(update_fields=["leave_balance", "recovery_balance"])

                # ✅ FIX: store exactly how much came from recovery for clean refund later
                self.recovery_days_deducted = recovery_taken
                self.balance_deducted       = True
                super().save(update_fields=["balance_deducted", "recovery_days_deducted"])

                # ✅ Same safeguard as exit:
                # After this approval consumes balance, re-check the user's other
                # Pending leaves oldest-first. Any request that is no longer
                # coverable by the remaining virtual balances is reverted to Draft
                # so it cannot continue in the approval chain with insufficient balance.
                virtual_leave_balance    = Decimal(str(user.leave_balance))
                virtual_recovery_balance = Decimal(str(user.recovery_balance))

                pending_others = (
                    Leave.objects
                    .filter(user=user, status="Pending")
                    .exclude(pk=self.pk)
                    .order_by("submitted_on", "pk")
                )

                for pending_leave in pending_others:
                    pending_days = Decimal(str(pending_leave.number_of_days))
                    sim_remaining = pending_days

                    # Case 1 — checkbox not checked:
                    #   sim_recovery_used = 0
                    #   sim_remaining     = pending_days
                    #
                    # Case 2 — checkbox checked:
                    #   recovery covers all   -> leave untouched
                    #   recovery partial      -> rest stays on leave balance
                    if pending_leave.use_recovery_balance and virtual_recovery_balance > 0:
                        if virtual_recovery_balance >= sim_remaining:
                            sim_recovery_used = sim_remaining
                            sim_remaining     = Decimal("0")
                        else:
                            sim_recovery_used = virtual_recovery_balance
                            sim_remaining    -= virtual_recovery_balance
                    else:
                        sim_recovery_used = Decimal("0")

                    projected_leave_balance = virtual_leave_balance - sim_remaining

                    if projected_leave_balance >= Decimal("-3"):
                        virtual_recovery_balance -= sim_recovery_used
                        virtual_leave_balance = projected_leave_balance
                    else:
                        Leave.objects.filter(pk=pending_leave.pk).update(
                            status="Draft",
                            submitted_on=None,
                        )
                        LeaveApprover.objects.filter(leave_id=pending_leave.pk).delete()

            # REFUND — when Approved → Declined/Cancelled/Pending/Reopened
            # NOTE: The date restriction (before start date) is enforced in the VIEW
            # for regular employees. The model always refunds when balance_deducted=True
            # so that Admin cancellations and deletions also trigger the refund correctly.
            elif (
                old_status == "Approved"
                and self.status in ["Declined", "Pending", "Cancelled", "Reopened"]
                and self.balance_deducted
            ):
                # ✅ FIX: restore each bucket exactly what was taken from it
                # No date check here — the view already blocks employees from
                # cancelling after the start date. Admins can cancel any time.
                recovery_refund = Decimal(str(self.recovery_days_deducted))
                leave_refund    = days - recovery_refund

                user.recovery_balance = Decimal(str(user.recovery_balance)) + recovery_refund
                user.leave_balance    = leave_balance + leave_refund
                user.save(update_fields=["leave_balance", "recovery_balance"])

                self.recovery_days_deducted = Decimal("0")
                self.balance_deducted       = False
                super().save(update_fields=["balance_deducted", "recovery_days_deducted"])




# =====================================================
# APPROVERS
# Sequential chain — created ONLY when leave is submitted (Draft → Pending)
# =====================================================

class LeaveApprover(models.Model):

    STATUS = (
        ('Waiting',  'Waiting'),   # not yet their turn
        ('Pending',  'Pending'),   # active — awaiting this approver's decision
        ('Approved', 'Approved'),
        ('Declined', 'Declined'),
        ('Reopened', 'Reopened'),  # leave was reopened by TM/Admin — approver row archived
    )

    leave = models.ForeignKey(
        Leave, related_name="approvers", on_delete=models.CASCADE
    )
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="leave_approvals"
    )

    role  = models.CharField(max_length=100)
    order = models.PositiveIntegerField()

    approved = models.CharField(max_length=20, choices=STATUS, default="Waiting"# represents approver decision status
                                )
    decision = models.CharField(max_length=255, blank=True, null=True)
    decision_date = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]
        # unique_together removed — multiple approvers can share the same order
        # (parallel approval: all PMs/SMs activate at order=1 simultaneously)

    def __str__(self):
        return f"{self.user} — {self.leave.leave_id} [{self.approved}]"

    def save(self, *args, **kwargs):

        with transaction.atomic():

            old_status = None
            if self.pk:
                old_status = LeaveApprover.objects.get(pk=self.pk).approved

            # ── guard: approver must be Pending to act ──────────────────────────────
            if self.approved in ("Approved", "Declined"):
                if old_status not in ("Pending",):
                    raise ValidationError("This approver is not active yet.")

            super().save(*args, **kwargs)

            # ── DECLINED → any single rejection = leave Declined immediately ─────────
            if self.approved == "Declined":
                leave        = self.leave
                leave.status = "Declined"
                leave.save()
                # deactivate all remaining approvers
                self.leave.approvers.exclude(pk=self.pk).update(is_active=False)
                return

            # ── APPROVED → check if whole parallel group is done ────────────────
            if self.approved == "Approved" and old_status != "Approved":

                current_order = self.order

                # Are there still approvers at this level who have NOT approved?
                still_waiting = self.leave.approvers.filter(
                    order=current_order,
                    is_active=True,
                ).exclude(approved="Approved").exists()

                if still_waiting:
                    # Other parallel approvers haven't decided yet — wait
                    return

                # All at this level approved → find the next order level
                next_order = (
                    self.leave.approvers
                    .filter(order__gt=current_order, approved="Waiting", is_active=True)
                    .order_by("order")
                    .values_list("order", flat=True)
                    .first()
                )

                if next_order is not None:
                    # Activate ALL approvers at the next level simultaneously
                    self.leave.approvers.filter(
                        order=next_order,
                        approved="Waiting",
                        is_active=True,
                    ).update(approved="Pending")

                else:
                    # No more levels → leave is fully Approved
                    from attendance.models import Attendance

                    leave        = self.leave
                    leave.status = "Approved"
                    leave.save()

                    # Create Attendance records (Mon–Fri only)
                    current = leave.leave_start
                    while current <= leave.leave_end:
                        if current.weekday() < 5:
                            Attendance.objects.get_or_create(
                                employee=leave.user,
                                date=current,
                                defaults={"status": "Leave"}
                            )
                        current += timedelta(days=1)
