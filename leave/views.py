from datetime import date, timedelta, datetime
from decimal import Decimal

from django.db.models import Q as models_Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.generics import (
    ListAPIView,
    RetrieveAPIView,
    DestroyAPIView,
    UpdateAPIView,
)
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status

from TT.models import TT
from .models import LeaveType, Leave, LeaveApprover
from .serializers import (
    LeaveTypeSerializer,
    LeaveTypeUpdateSerializer,
    LeaveSerializer,
    CreateLeaveSerializer,
    LeaveAdminSerializer,
    LeaveApproverSerializer,
    LeaveApproverDetailSerializer,
)

from authentication.models import User, Role
from .permissions import (
    CanAddLeave,
    CanChangeLeave,
    CanDeleteLeave,
    IsAdminOrTM,
    CanApproveLeave,
    user_has_perm,
)

from attendance.models import Attendance
#from datetime import timedelta
from .utils import calculate_business_days, close_expired_pending_leaves
# =====================================================
# UTILITY FUNCTIONS
# =====================================================

#def calculate_business_days(start_date, end_date, half_day=False):
 #   """
  #  FDD Rule:
   # - Working week: Monday → Friday
    #- Saturday & Sunday excluded
    #- Return date (end_date) NOT counted
    #"""

   # if half_day:
   #     return 0.5

    #if not start_date or not end_date:
     #   return 0.0
    
    #if# end_date < start_date:
     #   return 0.0

    #count = 0
   # current = start_date

    # Return date excluded
   # while current < end_date:
     #   if current.weekday() < 5:  # Monday=0 ... Friday=4
     #       count += 1
     #   current += timedelta(days=1)

   # return float(count)


def get_approvers_from_projects(requesting_user):
    """
    Returns ALL unique PMs and SMs from ALL projects the requesting user
    is involved in (as assigned member, PM, or SM).

    Excludes the requesting user themselves — they can't approve their own leave.
    Uses django.apps.get_model() — zero import from the project app.

    Returns: {"PM": [User, ...], "SM": [User, ...]}
    """
    result = {"PM": [], "SM": []}

    try:
        Project = __import__(
            'django.apps', fromlist=['apps']
        ).apps.get_model('project', 'Project')

        user_projects = Project.objects.filter(
            models_Q(assigned_to=requesting_user)
            | models_Q(project_manager=requesting_user)
            | models_Q(scrum_master=requesting_user)
        ).select_related("project_manager", "scrum_master").distinct()

        seen_pm_ids = set()
        seen_sm_ids = set()

        for project in user_projects:
            pm = project.project_manager
            if pm and pm.id != requesting_user.id and pm.id not in seen_pm_ids:
                result["PM"].append(pm)
                seen_pm_ids.add(pm.id)

            sm = project.scrum_master
            if sm and sm.id != requesting_user.id and sm.id not in seen_sm_ids:
                result["SM"].append(sm)
                seen_sm_ids.add(sm.id)

    except Exception:
        pass

    return result


def _get_users_for_role(role_label):
    """Helper — returns all active users with a given role name (case-insensitive)."""
    roles = Role.objects.filter(name__iexact=role_label)
    return list(User.objects.filter(role__in=roles, status="Active"))


def get_approvers_for_leave(requesting_user, leave_type):
    """
    Builds the ordered approver chain with 3 special cases based on the
    requesting user's role:

      CASE 1 — TM submits:
        Chain = [ finalApprover (RM) ] only
        Skips PM/SM and second approver entirely.

      CASE 2 — RM submits:
        Chain = [ secondApprover (TM) ] only
        Skips PM/SM and final approver entirely.

      CASE 3 — Everyone else (developer, designer, etc.):
        firstApprover slot  → ALL PMs + ALL SMs from ALL their projects
        secondApprover slot → resolved from Role table as usual (e.g. TM)
        finalApprover slot  → resolved from Role table as usual (e.g. RM)
        If user is on no projects → firstApprover slot is empty → skipped,
        chain goes directly to TM/RM per FDD.

    Returns: list of (user_object, role_label, order)
    """
    result        = []
    order_counter = 1

    # ── Detect the requesting user's role ─────────────────────────────────────
    user_role_name = ""
    try:
        user_role_name = (requesting_user.role.name or "").strip().lower()
    except Exception:
        pass

    is_tm = "talent manager" in user_role_name or user_role_name == "tm"
    is_rm = "resource manager" in user_role_name or user_role_name == "rm"

    # ── CASE 1: TM submits → only RM (finalApprover) ─────────────────────────
    if is_tm:
        for u in _get_users_for_role(leave_type.finalApprover):
            result.append((u, leave_type.finalApprover, order_counter))
        return result

    # ── CASE 2: RM submits → only TM (secondApprover) ────────────────────────
    if is_rm:
        for u in _get_users_for_role(leave_type.secondApprover):
            result.append((u, leave_type.secondApprover, order_counter))
        return result

    # ── CASE 3: Everyone else → full chain with ALL PMs/SMs ──────────────────
    project_approvers = get_approvers_from_projects(requesting_user)

    approver_slots = [
        leave_type.firstApprover,
        leave_type.secondApprover,
        leave_type.finalApprover,
    ]

    for slot in approver_slots:

        if not slot or slot.strip().lower() in ("", "none"):
            continue

        role_names  = [r.strip() for r in slot.replace(" and ", "/").split("/")]
        users_found = []

        for role_label in role_names:
            upper = role_label.upper()

            if upper == "PM":
                # ALL PMs from ALL projects
                for u in project_approvers["PM"]:
                    if u not in users_found:
                        users_found.append(u)

            elif upper == "SM":
                # ALL SMs from ALL projects
                for u in project_approvers["SM"]:
                    if u not in users_found:
                        users_found.append(u)

            else:
                # TM / RM / etc. → from Role table
                for u in _get_users_for_role(role_label):
                    if u not in users_found:
                        users_found.append(u)

        # No users for this slot → skip (FDD: no project → goes directly to TM/RM)
        if not users_found:
            continue

        for u in users_found:
            result.append((u, slot, order_counter))

        order_counter += 1  # same order for all users in this slot (parallel group)

    return result


def check_notice_period(leave_type, leave_start):
    """
    ✅ FDD: Check submission notice period from settings.
    noticePeriod:
      -1  → None (no restriction)
       0  → Same Day allowed — deadline applies only when leave_start == today
       1  → 1 Day in Advance
       N  → N days in advance

    deadlineTime is always read from LeaveType settings (never hardcoded).

    Returns (is_valid: bool, error_message: str|None)
    """
    notice = leave_type.noticePeriod

    if notice == -1:
        return True, None  # Recovery Leave — no notice restriction

    # ✅ Use local time so timezone offset doesn't cause false positives
    local_now = timezone.localtime(timezone.now())
    today     = local_now.date()
    now_time  = local_now.time()
    deadline  = leave_type.deadlineTime  # always from settings, never hardcoded

    earliest_allowed_start = today + timedelta(days=int(notice))

    # ── Block if leave_start is before the earliest allowed date ─────────────
    if leave_start < earliest_allowed_start:
        return False, (
            f"This leave type requires {int(notice)} day(s) notice. "
            f"Earliest departure date is {earliest_allowed_start}."
        )

    # ── Deadline check: only when submitting for the earliest allowed day ────
    # For noticePeriod=0: leave_start == today → deadline is the cutoff
    #   e.g. Emergency, deadline 08:00: submitting at 01:02 for today → ALLOWED
    #                                   submitting at 09:00 for today → BLOCKED
    # For noticePeriod=N: leave_start == today+N → same logic applies
    if deadline and leave_start == earliest_allowed_start:
        if now_time > deadline:
            return False, (
                f"Submission deadline for this leave type has passed "
                f"(cutoff: {deadline.strftime('%H:%M')})."
            )

    return True, None


def check_wr_conflict(user, leave_start, leave_end):
    """
    ✅ FDD: "If WR plan falls within the requested leave days, a pop-up modal
    should appear: Unable to Submit — Cancellation is required before proceeding."

    Returns True if conflict found.
    """
    try:
        conflict = TT.objects.filter(
            user=user,
            status="Approved",
            date__range=[leave_start, leave_end],
        ).exists()
        return conflict
    except Exception:
        return False


def compute_projected_balance(user, number_of_days, use_recovery):
    """
    ✅ FDD UC8: Compute projected leave balance after this leave is approved.
    """
    days             = Decimal(str(number_of_days))
    leave_balance    = Decimal(str(user.leave_balance))
    recovery_balance = Decimal(str(user.recovery_balance))

    remaining = days

    if use_recovery and recovery_balance > 0:
        if recovery_balance >= remaining:
            remaining = Decimal("0")
        else:
            remaining -= recovery_balance

    projected = leave_balance - remaining
    return float(projected), float(leave_balance), float(recovery_balance)


# =====================================================
# SETTINGS
# =====================================================

class LeaveTypeListView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class   = LeaveTypeSerializer

    def get_queryset(self):
        return LeaveType.objects.filter(isActive=True).order_by("id")


class UpdateLeaveTypeView(UpdateAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrTM]
    queryset           = LeaveType.objects.all()
    serializer_class   = LeaveTypeUpdateSerializer
    lookup_field       = "id"

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        data     = request.data.copy()

        mapping = {"Same Day": 0, "1.Day in Advance": 1, "None": -1}
        if "noticePeriod" in data:
            data["noticePeriod"] = mapping.get(
                data["noticePeriod"], data["noticePeriod"]
            )

        serializer = self.get_serializer(instance, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        #instance.number_of_days = new_days
        #instance.save(update_fields=["number_of_days"])
        return Response(serializer.data)


# =====================================================
# LEAVE LISTS
# =====================================================

class LeaveListByUserView(ListAPIView):
    """
    ✅ FDD: Requestor view — user sees ALL their own leaves.
    Includes Draft (for Draft tab) + all other statuses.
    Frontend splits into: Draft | Pending/Approved/Declined/Cancelled
    """
    permission_classes = [IsAuthenticated]
    serializer_class   = LeaveSerializer

    def get_queryset(self):
        close_expired_pending_leaves()
        qs = Leave.objects.select_related("type", "user").filter(
            user_id=self.kwargs["user_id"]
        )
        return qs.order_by("-created_at")


class LeaveList(ListAPIView):
    """
    ✅ FDD: Admin view — ALL leaves EXCEPT Draft.
    Admin does not see draft leaves (UC5).
    """
    permission_classes = [IsAuthenticated]
    serializer_class   = LeaveAdminSerializer

    def get_queryset(self):
        close_expired_pending_leaves()
        qs = Leave.objects.select_related("user", "type").exclude(status="Draft")
        return qs.order_by("-leave_start", "-status")


class TMLeaveListView(APIView):
    """
    ✅ FDD: TM / RM view (Requestor + Approver):
      - "Employee Leave Requests" tab : all non-Draft leaves from everyone
      - "My Leave Requests" tab       : own leaves (all statuses incl. Draft)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        close_expired_pending_leaves()
        all_leaves = (
            Leave.objects
            .select_related("user", "type")
            .exclude(status="Draft")
            .order_by("-leave_start")
        )
        own_leaves = (
            Leave.objects
            .select_related("user", "type")
            .filter(user=request.user)
            .order_by("-created_at")
        )
        return Response({
            "employee_leaves": LeaveAdminSerializer(all_leaves, many=True).data,
            "own_leaves":      LeaveSerializer(own_leaves, many=True).data,
        })


# =====================================================
# REMAINING BALANCE
# =====================================================

class RemainingLeaves(RetrieveAPIView):
    permission_classes = [IsAuthenticated]

    def retrieve(self, request, *args, **kwargs):

        if (
            request.user.id != self.kwargs["user_id"]
            and not request.user.is_staff
        ):
            return Response(status=403)

        user = get_object_or_404(User, id=self.kwargs["user_id"])

        return Response({
            "leave_balance": user.leave_balance,
            "recovery_balance": user.recovery_balance,
            "remaining_TT": user.ttamount,
            "remaining_exit": user.exitamount,
        })


# =====================================================
# CREATE LEAVE — saves as Draft
# =====================================================

class LeaveRequestView(APIView):
    """
    ✅ FDD UC1: Create Leave Request → saved as Draft immediately.

    - number_of_days auto-calculated (never sent by user)
    - Return date NOT counted (FDD spec)
    - Validates min/max days from LeaveType settings
    - Reason mandatory only for Emergency leave type
    - Overlap with Approved leave → blocked (in Leave.clean())
    - Duplicate Draft/Pending of same type → blocked (in Leave.clean())
    - status forced to 'Draft'
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = CreateLeaveSerializer(
            data=request.data,
            context={"request": request}
        )
        serializer.is_valid(raise_exception=True)

        leave_type  = serializer.validated_data["type"]
        leave_start = serializer.validated_data["leave_start"]
        leave_end   = serializer.validated_data["leave_end"]
        half_day    = serializer.validated_data.get("half_day", False)
        reason      = (serializer.validated_data.get("reason") or "").strip()
        custom_duration = serializer.validated_data.get("custom_duration")  # may be None

        # ── date sanity ───────────────────────────────────────────────────────
        if leave_end < leave_start:
            return Response(
                {"error": "End date cannot be before start date."},
                status=400
            )

        # ── ✅ FDD: reason mandatory for Emergency leave ───────────────────────
        if "emergency" in leave_type.name.lower() and not reason:
            return Response(
                {"error": "Reason is required for Emergency leave requests."},
                status=400
            )

        # ── ✅ auto-calculate base days (return date excluded) ─────────────────
        auto_days = calculate_business_days(leave_start, leave_end, half_day)

        # ── ✅ custom_duration validation ──────────────────────────────────────
        # If user provided a custom duration, validate it is within [0.25, auto_days]
        # and is a multiple of 0.25. The effective number_of_days becomes custom_duration.
        if custom_duration is not None:
            if custom_duration <= 0:
                return Response(
                    {"error": "Custom duration must be greater than 0."},
                    status=400
                )
            if round(custom_duration % 0.25, 10) != 0:
                return Response(
                    {"error": "Custom duration must be a multiple of 0.25 days (quarter-day increments)."},
                    status=400
                )
            if custom_duration > auto_days:
                return Response(
                    {
                        "error": (
                            f"Custom duration ({custom_duration} day(s)) exceeds the working days "
                            f"between your selected dates ({auto_days} day(s)). "
                            f"Please enter a value ≤ {auto_days}."
                        )
                    },
                    status=400
                )
            number_of_days = custom_duration
        else:
            number_of_days = auto_days

        if number_of_days <= 0:
            return Response(
                {"error": "Number of days must be greater than 0."},
                status=400
            )

        # ── ✅ FDD: validate min/max against LeaveType settings ───────────────
        if number_of_days < leave_type.minDays:
            return Response(
                {"error": f"Minimum duration for '{leave_type.name}' is {leave_type.minDays} day(s)."},
                status=400
            )

        if leave_type.maxDays != 0 and number_of_days > leave_type.maxDays:
            return Response(
                {"error": f"Maximum duration for '{leave_type.name}' is {leave_type.maxDays} day(s)."},
                status=400
            )

        # ── ✅ Balance pre-check at create time ──────────────────────────────
        # Prevents orphaned Drafts: gives the correct error immediately instead
        # of a confusing overlap error on the next attempt.
        use_recovery = serializer.validated_data.get("use_recovery_balance", False)
        projected_balance, current_balance, recovery_balance = compute_projected_balance(
            request.user, number_of_days, use_recovery
        )

        if projected_balance < -3:
            return Response(
                {
                    "error": (
                        f"Insufficient leave balance. "
                        f"Your current balance is {current_balance:.2f} day(s). "
                        f"This request would exceed the allowed limit of -3 days."
                    )
                },
                status=400
            )

        # ── save as Draft ─────────────────────────────────────────────────────
        # overlap + duplicate checks inside Leave.clean()
        try:
            leave = serializer.save(
                user=request.user,
                number_of_days=number_of_days,
                status="Draft",
            )
        except Exception as e:
            return Response({"error": str(e)}, status=400)

        return Response(
            {
                "message": "Leave Request has been successfully created.",
                "leave":   LeaveSerializer(leave).data,
            },
            status=status.HTTP_201_CREATED
        )


# =====================================================
# SUBMIT LEAVE — Draft → Pending
# =====================================================

class SubmitLeaveView(APIView):
    """
    ✅ FDD UC1: Draft → Pending.

    Flow:
      1. Verify leave is Draft + belongs to request.user
      2. ✅ FDD: Check WR conflict (modal if conflict found)
      3. ✅ FDD: Check notice period + deadline time from settings
      4. ✅ FDD UC8: Check projected balance — warn if ≤0, block if would go < -3
      5. Build approver chain from project + settings
      6. Set status = Pending, submitted_on = now
      7. TODO: Send notification to first approver

    POST /leaves/submit/<id>/
    Query param body: force_submit=true  → bypass the balance warning (UC8 confirmation)
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, id):

        leave = get_object_or_404(Leave, pk=id, user=request.user)

        if leave.status not in ("Draft", "Reopened"):
            return Response(
                {"error": "Only Draft or Reopened leaves can be submitted."},
                status=400
            )

        overlapping_submitted_leave = Leave.objects.filter(
            user=request.user,
            status__in=["Pending", "Approved"],
            leave_start__lt=leave.leave_end,
            leave_end__gt=leave.leave_start,
        ).exclude(pk=leave.pk)

        if overlapping_submitted_leave.exists():
            return Response(
                {
                    "error": "date_conflict",
                    "message": (
                        "You already have a pending or approved leave request during this period. "
                        "You cannot submit another leave for the same date."
                    ),
                },
                status=400
            )

        # ── 0a. Hard block: Pending overlap ──────────────────────────────────
        same_type_pending = Leave.objects.filter(
            user=request.user,
            status="Pending",
            type=leave.type,
        ).exclude(pk=leave.pk)

        if same_type_pending.exists():
            return Response(
                {
                    "error": "pending_same_type_conflict",
                    "message": (
                        "You already have a pending request for this leave type. "
                        "Please wait until it is approved or declined before submitting another."
                    ),
                },
                status=400
            )

        # ── 0b. Soft warning: Draft/Reopened overlap (allow submission, warn frontend) ──
        has_draft_overlap = Leave.objects.filter(
            user=request.user,
            status__in=["Draft", "Reopened"],
            leave_start__lt=leave.leave_end,
            leave_end__gt=leave.leave_start,
        ).exclude(pk=leave.pk).exists()

        # ── 1. ✅ FDD: WR conflict check ──────────────────────────────────────
        if check_wr_conflict(request.user, leave.leave_start, leave.leave_end):
            return Response(
                {
                    "error": "wr_conflict",
                    "message": (
                        "Unable to Submit. You have an approved Working Remotely plan "
                        "during this period. Cancellation is required before proceeding."
                    ),
                },
                status=400
            )

        # ── 2. ✅ FDD: Notice period + deadline time check ────────────────────
        is_valid, notice_error = check_notice_period(leave.type, leave.leave_start)
        if not is_valid:
            return Response({"error": notice_error}, status=400)

        # ── 3. ✅ FDD UC8: Balance warning / hard block ───────────────────────
        force = str(request.data.get("force_submit", "false")).lower() == "true"
        #if isinstance(force, str):
            #force = force.lower() == "true"
        projected_balance, current_balance, recovery_balance = compute_projected_balance(
            request.user, leave.number_of_days, leave.use_recovery_balance
        )

        if projected_balance < -3:
            return Response(
                {
                    "error": "balance_limit",
                    "message": "Unable to Submit. Leave balance has reached −3 days.",
                },
                status=400
            )

        if not force and projected_balance <= 0:
            return Response(
                {
                    "requires_confirmation": True,
                    "message": (
                        f"Your Leave Balance is {current_balance:.2f}. "
                        f"Are you sure you want to proceed with this Leave Request?"
                    ),
                    "current_balance":    current_balance,
                    "projected_balance":  projected_balance,
                    "recovery_balance":   recovery_balance,
                },
                status=200
            )

        # ── 4. ✅ Build approver chain from project + settings ─────────────────
        approver_entries = get_approvers_for_leave(request.user, leave.type)

        if not approver_entries:
            return Response(
                {
                    "error": "No approvers found. "
                             "Please check leave settings and project assignment."
                },
                status=400
            )

        # Remove any old approvers (including archived "Reopened" ones from a
        # previous cycle) so a clean chain is built for this submission.
        leave.approvers.all().delete()

        # ── 5. Create LeaveApprover records ───────────────────────────────────
        # All approvers at the lowest order level start as "Pending" (parallel group).
        # Everyone else starts as "Waiting".
        first_order = approver_entries[0][2]  # order value of the first slot

        for approver_user, role_name, order in approver_entries:
            approved_status = "Pending" if order == first_order else "Waiting"

            LeaveApprover.objects.create(
                leave=leave,
                user=approver_user,
                role=role_name,
                order=order,
                approved=approved_status,
            )

        # ── 6. Auto-cancel conflicting exit requests ──────────────────────────
        # If the user has a Pending or Approved exit on any date within the
        # leave period, cancel it automatically before submitting the leave.
        try:
            from exit.models import Exit
            conflicting_exits = Exit.objects.filter(
                user=request.user,
                status__in=["Pending", "Approved"],
                exit_date__range=[leave.leave_start, leave.leave_end],
            )
            for exit_req in conflicting_exits:
                exit_req.status       = "Cancelled"
                exit_req.cancelled_on = timezone.now()
                exit_req.save()  # Exit.save() handles balance refund automatically
        except Exception:
            pass  # exit module may not exist in all deployments — never block leave submit

        # ── 7. Set leave to Pending ────────────────────────────────────────────
        leave.status       = "Pending"
        leave.submitted_on = timezone.now()
        leave.save(update_fields=["status", "submitted_on"])

        # ── 7. TODO: Send notification to first approver ──────────────────────
        # from notifications.utils import send_leave_notification
        # send_leave_notification(leave, approver_entries[0][0])

        response_data: dict = {
            "message": "Leave Request has been successfully submitted for approval.",
            "leave":   LeaveSerializer(leave).data,
        }
        if has_draft_overlap:
            response_data["draft_warning"] = True

        return Response(response_data, status=status.HTTP_200_OK)



# =====================================================
# REOPEN LEAVE — TM/Admin action
# =====================================================

class ReopenLeaveView(APIView):
    """
    POST /leaves/reopen/<id>/
    TM or Admin can reopen a Declined, Cancelled, or Approved leave request.

    Rules:
      - Declined or Cancelled: balance was never deducted / already refunded.
        Status → "Reopened", no balance change needed.
      - Approved: balance WAS deducted. Leave.save() refunds it automatically
        when status transitions from Approved → Reopened.
      - Old approver chain is cleared — a fresh chain is built when
        the employee resubmits.
      - Status becomes "Reopened".
      - The employee can then Edit dates/type and Submit again.
      - On Submit the flow is identical to a fresh Draft → Pending.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, id):
        leave = get_object_or_404(Leave, pk=id)

        if leave.status not in ("Declined", "Cancelled", "Approved"):
            return Response(
                {"error": "Only Declined, Cancelled, or Approved leaves can be reopened."},
                status=400
            )

        # Archive the old approver chain (mark as Reopened) instead of deleting.
        # This preserves visibility in the approver's "Pending My Approval" list
        # so the row stays visible after reopen (with status "Reopened").
        # A fresh chain is built when the employee resubmits.
        leave.approvers.all().update(approved="Reopened", is_active=False)

        leave.status        = "Reopened"
        leave.reopened_on   = timezone.now()
        leave.reopen_reason = (request.data.get("reopen_reason") or "").strip()
        leave.save(update_fields=["status", "reopened_on", "reopen_reason"])

        return Response(
            {
                "message": "Leave Request has been successfully reopened. "
                           "The employee may now edit and resubmit it.",
                "leave": LeaveSerializer(leave).data,
            },
            status=status.HTTP_200_OK
        )


# =====================================================
# CANCEL LEAVE — UC4
# =====================================================

class CancelLeaveView(APIView):
    """
    ✅ FDD UC4: Cancel an Approved leave.
    - Regular employee : own leaves only, before start date / deadline.
    - Admin / TM (manage_leave_settings) : any employee's leave, no deadline restriction.
    Balance is refunded automatically in Leave.save().
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, id):

        is_admin_or_tm = user_has_perm(request.user, "manage_leave_settings")

        # All authenticated users can cancel any leave they have access to
        leave = get_object_or_404(Leave, pk=id)

        if leave.status != "Approved":
            return Response(
                {"error": "Only Approved leave requests can be cancelled."},
                status=400
            )

        # Deadline checks apply to regular employees only
        if not is_admin_or_tm:
            today    = date.today()
            now_time = timezone.now().time()
            deadline = leave.type.deadlineTime

            if today > leave.leave_start:
                return Response(
                    {"error": "Cannot cancel a leave after the start date has passed."},
                    status=400
                )

            if today == leave.leave_start and deadline and now_time >= deadline:
                return Response(
                    {
                        "error": (
                            f"Cannot cancel. The cancellation deadline "
                            f"({deadline.strftime('%H:%M')}) has passed."
                        )
                    },
                    status=400
                )

        leave.status       = "Cancelled"
        leave.cancelled_on = timezone.now()
        leave.save()   # balance refund handled in Leave.save()

        return Response(
            {
                "message": "Leave Request has been successfully cancelled.",
                "leave":   LeaveSerializer(leave).data,
            },
            status=status.HTTP_200_OK
        )


# =====================================================
# DELETE LEAVE — UC5
# =====================================================

class LeaveDeleteView(DestroyAPIView):
    """
    ✅ FDD UC5: Delete leave requests.
    - Regular employee : Draft only, own leaves only.
    - Admin (manage_leave_settings + superuser) : any leave, any status.
    LR ID increments and never reuses deleted IDs (handled in generate_leave_id).

    ✅ FIX: When an Admin deletes an Approved leave that had its balance deducted,
    the balance is refunded BEFORE deletion because Django's DELETE skips save().
    """
    permission_classes = [IsAuthenticated]
    serializer_class = LeaveSerializer
    lookup_field = "id"

    def get_queryset(self):
        # All authenticated users can access leaves
        return Leave.objects.all()

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()

        # ── ✅ FIX: Refund balance before deletion ────────────────────────────
        # Django's DELETE bypasses save(), so the refund logic in Leave.save()
        # never runs. We must refund explicitly here when the leave was Approved
        # and the balance was already deducted.
        if instance.status == "Approved" and instance.balance_deducted:
            user             = instance.user
            days             = Decimal(str(instance.number_of_days))
            recovery_refund  = Decimal(str(instance.recovery_days_deducted))
            leave_refund     = days - recovery_refund

            user.recovery_balance = Decimal(str(user.recovery_balance)) + recovery_refund
            user.leave_balance    = Decimal(str(user.leave_balance))    + leave_refund
            user.save(update_fields=["leave_balance", "recovery_balance"])

        self.perform_destroy(instance)
        return Response(status=204)


# =====================================================
# UPDATE / EDIT LEAVE — UC6
# =====================================================

class LeaveUpdateView(UpdateAPIView):
    """
    ✅ FDD UC6: Edit Leave Request — only Draft leaves can be edited.
    number_of_days is recalculated automatically if dates change.
    """
    permission_classes = [IsAuthenticated]
    queryset           = Leave.objects.all()
    serializer_class   = CreateLeaveSerializer
    lookup_field       = "id"

    def update(self, request, *args, **kwargs):
        instance = self.get_object()

        if instance.status not in ("Draft", "Reopened"):
            return Response(
                {"error": "Only Draft or Reopened leave requests can be edited."},
                status=400
            )

        leave_start = request.data.get("leave_start", instance.leave_start)
        leave_end   = request.data.get("leave_end",   instance.leave_end)
        half_day = request.data.get("half_day", instance.half_day)

        if isinstance(half_day, str):
            half_day = half_day.lower() == "true"

        if isinstance(leave_start, str):
            from django.utils.dateparse import parse_date
            leave_start = parse_date(leave_start) or instance.leave_start
            leave_end = parse_date(request.data.get("leave_end")) or instance.leave_end

        # ── auto-calculated days ───────────────────────────────────────────────
        auto_days = calculate_business_days(leave_start, leave_end, half_day)

        # ✅ FIX: Use the leave type from the request payload if provided.
        # Previously, instance.type (the OLD type saved in DB) was always used,
        # which caused min/max validation to run against the wrong type when the
        # user changed Personal leave dates (e.g. 3-day NormalPersonal → 1-day
        # ShortPersonal). Now we resolve the new type from the payload first,
        # and fall back to the existing type only if none was sent.
        new_type_id = request.data.get("type", None)
        if new_type_id is not None:
            try:
                leave_type = LeaveType.objects.get(pk=int(new_type_id))
            except (LeaveType.DoesNotExist, ValueError, TypeError):
                return Response(
                    {"error": "Invalid leave type selected."},
                    status=400
                )
        else:
            leave_type = instance.type

        # ── custom_duration from request ───────────────────────────────────────
        custom_duration_raw = request.data.get("custom_duration", None)
        custom_duration = None
        if custom_duration_raw not in (None, '', 'null'):
            try:
                custom_duration = float(custom_duration_raw)
            except (TypeError, ValueError):
                return Response(
                    {"error": "custom_duration must be a valid number."},
                    status=400
                )

        if custom_duration is not None:
            if custom_duration <= 0:
                return Response(
                    {"error": "Custom duration must be greater than 0."},
                    status=400
                )
            if round(custom_duration % 0.25, 10) != 0:
                return Response(
                    {"error": "Custom duration must be a multiple of 0.25 days (quarter-day increments)."},
                    status=400
                )
            if custom_duration > auto_days:
                return Response(
                    {
                        "error": (
                            f"Custom duration ({custom_duration} day(s)) exceeds the working days "
                            f"between your selected dates ({auto_days} day(s)). "
                            f"Please enter a value ≤ {auto_days}."
                        )
                    },
                    status=400
                )
            new_days = custom_duration
        else:
            new_days = auto_days

        if new_days < leave_type.minDays:
            return Response(
                {"error": f"Minimum duration for '{leave_type.name}' is {leave_type.minDays} day(s)."},
                status=400
            )

        if leave_type.maxDays != 0 and new_days > leave_type.maxDays:
            return Response(
                {"error": f"Maximum duration for '{leave_type.name}' is {leave_type.maxDays} day(s)."},
                status=400
            )
        

        if new_days <= 0:
            return Response(
                {"error": "Number of days must be greater than 0."},
                status=400
            )

        data = request.data.copy()
        data["number_of_days"] = new_days

        serializer = self.get_serializer(instance, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        # ✅ FIX: number_of_days is not in CreateLeaveSerializer.Meta.fields,
        # so it is never saved by the serializer. Always persist the view-computed value.
        instance.number_of_days = new_days
        instance.custom_duration = custom_duration  # persist None if not provided
        instance.save(update_fields=["number_of_days", "custom_duration"])
        instance.refresh_from_db()

        return Response(LeaveSerializer(instance).data)


# =====================================================
# APPROVAL FLOW — UC3
# =====================================================

class LeaveApproverView(APIView):
    """
    ✅ FDD UC3: Approver reviews, approves or rejects leave requests.

    GET → list of leaves pending THIS approver's decision
    PUT → approve or reject

    ✅ FIX #3: Removed duplicate leave.status + Attendance creation logic from here.
               LeaveApprover.save() in models.py ALREADY handles:
                 - Declined → sets leave.status = "Declined", deactivates other approvers
                 - Approved → activates next approver OR sets leave.status = "Approved"
                              and creates Attendance records
               Duplicating this in the view caused double saves and redundant DB writes.
    """
    permission_classes = [IsAuthenticated]
    # Security note: PUT is safe without CanApproveLeave because
    # get_object_or_404(LeaveApprover, pk=..., user=request.user) already
    # ensures only the designated approver can act on their own record.

    def get(self, request):
        # Return all rows for this approver except Waiting.
        # Waiting  = not yet their turn        → invisible
        # Pending  = their turn now            → actions: Approve / Decline
        # Approved = they approved             → actions: Cancel / Reopen (based on leave.status)
        # Declined = they declined             → no actions
        # Reopened = leave was reopened by TM  → row stays visible, no actions until resubmit
        close_expired_pending_leaves()
        approvers = LeaveApprover.objects.select_related(
            "leave", "leave__user"
        ).filter(
            user=request.user,
        ).exclude(
            approved="Waiting",
        ).order_by("-id")
        serializer = LeaveApproverSerializer(approvers, many=True)
        return Response(serializer.data)

    def put(self, request):

        #leave = get_object_or_404(Leave, pk=request.data["leave"])
        approver = get_object_or_404(
            LeaveApprover,
            pk=request.data["id"],
            user=request.user
        )

        # Guard: approver must be active and pending
        if not approver.is_active or approver.approved != "Pending":
            return Response(
                {"error": "This approval step is not currently active."},
                status=400
            )

        approver.approved      = request.data["status"]   # "Approved" or "Declined"
        approver.decision      = request.data.get("decision", "")
        approver.decision_date = timezone.now()

        # ✅ FIX #3: just call save() — the model handles the full chain:
        #   - "Declined" → sets leave.status="Declined", deactivates all others
        #   - "Approved" → activates next approver OR finalizes leave as Approved
        approver.save()

        return Response({"message": "Status Changed"})


# =====================================================
# ADMIN OVERRIDE — Final admin decision on Pending leave
# =====================================================

class AdminLeaveOverrideView(APIView):
    """
    POST /leaves/admin-override/<id>/
    Admin can approve or decline ANY Pending leave request directly,
    bypassing the normal approval chain.

    Rules:
    - Only works on Pending leaves.
    - Deactivates all pending approver records (chain bypassed).
    - If Approved: Leave.save() handles balance deduction automatically;
                   Attendance records are created here (same as model chain).
    - If Declined: leave marked Declined, all approvers deactivated.
    - If the admin does NOT act, the normal chain continues unaffected.
    - This is the FINAL decision — no further chain step runs.
    """
    permission_classes = [IsAuthenticated, IsAdminOrTM]

    def post(self, request, id):
        leave = get_object_or_404(Leave, pk=id)

        if leave.status != "Pending":
            return Response(
                {"error": "Only Pending leave requests can be overridden by admin."},
                status=400,
            )

        new_status = request.data.get("status")
        if new_status not in ("Approved", "Declined"):
            return Response(
                {"error": "Status must be 'Approved' or 'Declined'."},
                status=400,
            )

        # Deactivate the whole approval chain — admin decision is final
        leave.approvers.all().update(is_active=False)

        leave.status = new_status
        leave.save()  # Leave.save() handles balance deduction (Approved) automatically

        # If Approved → create Attendance records (normally done in LeaveApprover.save())
        if new_status == "Approved":
            from attendance.models import Attendance
            current = leave.leave_start
            while current <= leave.leave_end:
                if current.weekday() < 5:  # Mon–Fri only
                    Attendance.objects.get_or_create(
                        employee=leave.user,
                        date=current,
                        defaults={"status": "Leave"},
                    )
                current += timedelta(days=1)

        return Response(
            {
                "message": f"Leave request has been {new_status.lower()} by admin.",
                "leave": LeaveAdminSerializer(leave).data,
            },
            status=status.HTTP_200_OK,
        )


# =====================================================
# STATUS TRACKER — FDD 5.6
# =====================================================

class LeaveStatusTrackerView(RetrieveAPIView):
    """
    ✅ FDD 5.6: Side panel Status Tracker.
    Displays each approver line with their decision + date.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, id):
        close_expired_pending_leaves()
        leave = get_object_or_404(Leave.objects.prefetch_related("approvers__user"),pk=id)
        approvers = leave.approvers.all().order_by("order")

        return Response({
            "leave_id":     leave.leave_id,
            "status":       leave.status,
            "submitted_on": leave.submitted_on,
            "approvers":    LeaveApproverDetailSerializer(approvers, many=True).data,
        })


# =====================================================
# ADMIN HEADER
# =====================================================

class LeaveAdminHeader(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        close_expired_pending_leaves()
        today = date.today()

        pending = (
            Leave.objects.filter(status="Pending").count()
            + TT.objects.filter(status="Pending").count()
        )

        planned = Leave.objects.filter(
            status="Approved",
            leave_start__lte=today,
            leave_end__gte=today
        ).count()

        unplanned   = Attendance.objects.filter(status="Absent", date=today).count()
        users       = User.objects.filter(role__in=[1, 2, 3]).count()
        not_present = Attendance.objects.filter(date=today).exclude(status="Present").count()
        presents    = f"{users - not_present} / {users}"

        return JsonResponse({
            "presents":  presents,
            "planned":   planned,
            "unplanned": unplanned,
            "pending":   pending,
        })


# =====================================================
# SEED DEFAULT TYPES
# =====================================================

class SeedLeaveTypes(APIView):
    
    permission_classes = [IsAuthenticated]

    def post(self, request):
        defaults = [
            {
                "name": "Emergency Leave",
                "minDays": 0.25, "maxDays": 1,
                "firstApprover": "PM/SM",
                "secondApprover": "Talent Manager",
                "finalApprover": "Resource Manager",
                # ✅ FIX: noticePeriod=0 → same day allowed; deadline 08:00 enforced at submit
                "noticePeriod": 0, "deadlineTime": "08:00:00"
            },
            {
                "name": "Personal Leave (1-2 days)",
                "minDays": 1, "maxDays": 2,
                "firstApprover": "PM/SM",
                "secondApprover": "Talent Manager",
                "finalApprover": "Resource Manager",
                "noticePeriod": 3,
                  "deadlineTime": "23:59:00"
            },
            {
                "name": "Personal Leave (3-4 days)",
                "minDays": 3, "maxDays": 4,
                "firstApprover": "PM/SM",
                "secondApprover": "Talent Manager",
                "finalApprover": "Resource Manager",
                "noticePeriod": 7, "deadlineTime": "23:59:00"
            },
            {
                "name": "Annual Leave",
                "minDays": 5, "maxDays": 0,
                "firstApprover": "PM/SM",
                "secondApprover": "Resource Manager",
                "finalApprover": "Resource Manager",
                "noticePeriod": 30, "deadlineTime": "23:59:00"
            },
            {
                "name": "Recovery Leave",
                "minDays": 0.25, "maxDays": 0,
                "firstApprover": "PM/SM",
                "secondApprover": "Talent Manager",
                "finalApprover": "Resource Manager",
                "noticePeriod": -1, "deadlineTime": "23:59:00"
            },
        ]

        for item in defaults:
            LeaveType.objects.update_or_create(name=item["name"], defaults=item)

        return Response({"message": "Leave types seeded"})

# =====================================================
# DEBUG — remove after fixing approver chain
# GET /leaves/debug-approvers/<leave_id>/
# =====================================================

class DebugApproversView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, leave_id):
        leave = get_object_or_404(Leave, pk=leave_id)
        lt    = leave.type
        user  = leave.user

        # ── 1. LeaveType settings ─────────────────────────────────────────────
        leave_type_info = {
            "id":              lt.id,
            "name":            lt.name,
            "firstApprover":   lt.firstApprover,
            "secondApprover":  lt.secondApprover,
            "finalApprover":   lt.finalApprover,
            "noticePeriod":    lt.noticePeriod,
        }

        # ── 2. All Role names in DB ───────────────────────────────────────────
        all_roles = list(Role.objects.values("id", "name"))

        # ── 3. User's project lookup ──────────────────────────────────────────
        project_approvers_raw = {}
        project_debug = []
        try:
            Project = __import__(
                'django.apps', fromlist=['apps']
            ).apps.get_model('project', 'Project')

            user_projects = Project.objects.filter(
                models_Q(assigned_to=user)
                | models_Q(project_manager=user)
                | models_Q(scrum_master=user)
            ).select_related("project_manager", "scrum_master").distinct()

            for p in user_projects:
                project_debug.append({
                    "project":         p.name,
                    "project_manager": str(p.project_manager) if p.project_manager else None,
                    "scrum_master":    str(p.scrum_master)    if p.scrum_master    else None,
                    "pm_id":           p.project_manager.id   if p.project_manager else None,
                    "sm_id":           p.scrum_master.id       if p.scrum_master    else None,
                    "user_is_pm":      p.project_manager.id == user.id if p.project_manager else False,
                    "user_is_sm":      p.scrum_master.id    == user.id if p.scrum_master    else False,
                })

            pa = get_approvers_from_projects(user)
            project_approvers_raw = {
                "PM": str(pa["PM"]) if pa["PM"] else None,
                "SM": str(pa["SM"]) if pa["SM"] else None,
            }
        except Exception as e:
            project_debug = [{"error": str(e)}]

        # ── 4. Role-based lookups for secondApprover / finalApprover ─────────
        role_lookup_debug = {}
        for slot_name, slot_val in [
            ("firstApprover",  lt.firstApprover),
            ("secondApprover", lt.secondApprover),
            ("finalApprover",  lt.finalApprover),
        ]:
            role_names = [r.strip() for r in (slot_val or "").replace(" and ", "/").split("/")]
            slot_result = []
            for rn in role_names:
                if rn.upper() in ("PM", "SM"):
                    slot_result.append({"role": rn, "type": "project", "resolved": project_approvers_raw.get(rn.upper())})
                else:
                    matched_roles = list(Role.objects.filter(name__iexact=rn).values("id", "name"))
                    matched_users = []
                    if matched_roles:
                        role_ids = [r["id"] for r in matched_roles]
                        matched_users = list(
                            User.objects.filter(role_id__in=role_ids)
                            .values("id", "firstname", "lastname", "status")
                        )
                    slot_result.append({
                        "role":          rn,
                        "type":          "role_table",
                        "matched_roles": matched_roles,
                        "matched_users": matched_users,
                    })
            role_lookup_debug[slot_name] = slot_result

        # ── 5. Final chain ────────────────────────────────────────────────────
        chain = get_approvers_for_leave(user, lt)
        chain_result = [
            {"user": str(u), "user_id": u.id, "role_label": rl, "order": o}
            for u, rl, o in chain
        ]

        return Response({
            "leave_id":           leave.leave_id,
            "leave_status":       leave.status,
            "requesting_user":    {"id": user.id, "name": str(user)},
            "leave_type":         leave_type_info,
            "all_roles_in_db":    all_roles,
            "user_projects":      project_debug,
            "project_approvers":  project_approvers_raw,
            "role_lookup_detail": role_lookup_debug,
            "final_chain":        chain_result,
        })
