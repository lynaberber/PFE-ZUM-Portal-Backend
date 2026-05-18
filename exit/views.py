from datetime import date, datetime
from decimal import Decimal

from django.apps import apps as django_apps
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

from .models import ExitSettings, Exit, ExitApprover
from .serializers import (
    ExitSettingsSerializer,
    ExitSettingsUpdateSerializer,
    ExitSerializer,
    CreateExitSerializer,
    ExitAdminSerializer,
    ExitApproverSerializer,
    ExitApproverDetailSerializer,
)
from authentication.models import User, Role
from .utils import (
    calculate_exit_duration_hours,
    close_expired_pending_exits,
    get_user_exit_balance,
    is_current_month,
    is_past_datetime,
    is_exit_date_past,
    is_exit_period_started,
    set_user_exit_balance,
)

try:
    from leave.models import Leave
except ImportError:
    Leave = None


# =====================================================
# UTILITY FUNCTIONS
# =====================================================

def _get_users_for_role(role_label):
    """
    Returns all active users with a given role name (case-insensitive).
    """
    roles = Role.objects.filter(name__iexact=role_label)
    return list(User.objects.filter(role__in=roles, status__iexact="Active"))


def _format_exit_slot(exit_obj):
    return (
        f"{exit_obj.exit_date:%Y-%m-%d} "
        f"from {exit_obj.exit_start_time.strftime('%H:%M')} "
        f"to {exit_obj.exit_end_time.strftime('%H:%M')}"
    )


def _error_response(error_code, message, status_code=400, **extra):
    payload = {"error": error_code, "message": message}
    payload.update(extra)
    return Response(payload, status=status_code)


def get_approvers_from_projects(requesting_user):
    """
    Returns ALL unique PMs and SMs from ALL projects the requesting user
    is involved in. Excludes the requesting user themselves.
    Returns: {"PM": [User, ...], "SM": [User, ...]}
    """
    result = {"PM": [], "SM": []}
    try:
        Project = django_apps.get_model('project', 'Project')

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


def get_approvers_for_exit(requesting_user, settings):
    """
    Builds the approver chain for exit requests.

    IDENTICAL logic to get_approvers_for_leave() in leave/views.py with
    ONE structural difference: Exit has only 2 approval steps:
        - firstApprover  (e.g. PM/SM)
        - secondApprover (e.g. Talent Manager)
    Leave has 3 (first + second + final).

    Special-case exceptions (identical to Leave):
      - secondApprover submits → only finalApprover in chain
      - finalApprover  submits → only secondApprover in chain

    Returns: list of (user_object, role_label, order)
    """
    result        = []
    order_counter = 1

    user_role_name = ""
    try:
        user_role_name = (requesting_user.role.name or "").strip().lower()
    except Exception:
        pass

    second_role_name = (settings.secondApprover or "").strip().lower()
    final_role_name  = (settings.finalApprover  or "").strip().lower()

    # ── EXCEPTION 1: secondApprover submits → only finalApprover ─────────────
    if user_role_name == second_role_name:
        for u in _get_users_for_role(settings.finalApprover):
            result.append((u, settings.finalApprover, order_counter))
        return result

    # ── EXCEPTION 2: finalApprover submits → only secondApprover ─────────────
    if user_role_name == final_role_name:
        for u in _get_users_for_role(settings.secondApprover):
            result.append((u, settings.secondApprover, order_counter))
        return result

    # ── NORMAL CASE: everyone else → first + second ───────────────────────────
    project_approvers = get_approvers_from_projects(requesting_user)

    approver_slots = [
        settings.firstApprover,
        settings.secondApprover,
    ]

    for slot in approver_slots:
        if not slot or slot.strip().lower() in ("", "none"):
            continue

        role_names  = [r.strip() for r in slot.replace(" and ", "/").split("/")]
        users_found = []

        for role_label in role_names:
            upper = role_label.upper()

            if upper == "PM":
                for u in project_approvers["PM"]:
                    if u not in users_found:
                        users_found.append(u)
            elif upper == "SM":
                for u in project_approvers["SM"]:
                    if u not in users_found:
                        users_found.append(u)
            else:
                for u in _get_users_for_role(role_label):
                    if u not in users_found:
                        users_found.append(u)

        if not users_found:
            continue

        for u in users_found:
            result.append((u, slot, order_counter))

        order_counter += 1

    return result


def _get_active_settings():
    """Returns the active ExitSettings instance, or None if not configured."""
    return ExitSettings.objects.filter(isActive=True).first()


def check_leave_conflict_for_exit(user, exit_date):
    """
    Check if the user has a pending or approved LEAVE on the exit date.

    FIX: leave_end is the RETURN date — it is NOT a worked day.
    Actual leave days = leave_start  to  leave_end - 1 day (inclusive).
    So we use leave_end__gt (strict greater-than) instead of leave_end__gte,
    which correctly excludes the return date from the blocked range.

    Example:
      leave start=27/04, end (return)=30/04  →  worked leave days: 27, 28, 29
      exit on 27 → BLOCKED  
      exit on 29 → BLOCKED  
      exit on 30 → ALLOWED    (return date, not a leave day)

    Returns (has_conflict: bool, conflicting_leave_status: str|None)
    """
    if Leave is None:
        return False, None

    conflict = Leave.objects.filter(
        user=user,
        status__in=["Pending", "Approved"],
        leave_start__lte=exit_date,
        leave_end__gt=exit_date,        
    ).first()

    if conflict:
        return True, conflict.status
    return False, None


def get_conflicting_exits_for_leave(user, leave_start, leave_end):
    """
    Returns pending/approved exits that overlap the leave period.
    """
    close_expired_pending_exits(Exit.objects.filter(user=user, status="Pending"))
    return Exit.objects.filter(
        user=user,
        status__in=["Pending", "Approved"],
        exit_date__gte=leave_start,
        exit_date__lte=leave_end,
    ).order_by("exit_date", "exit_start_time")


# =====================================================
# SETTINGS
# =====================================================

class ExitSettingsListView(ListAPIView):
    """GET /exit/settings/ — returns all active exit settings."""
    permission_classes = [IsAuthenticated]
    serializer_class   = ExitSettingsSerializer

    def get_queryset(self):
        return ExitSettings.objects.filter(isActive=True).order_by("id")


class UpdateExitSettingsView(APIView):
    """PATCH /exit/settings/<id>/ — update exit authorization settings."""
    permission_classes = [IsAuthenticated]

    def patch(self, request, id):
        instance   = get_object_or_404(ExitSettings, pk=id)
        serializer = ExitSettingsUpdateSerializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(ExitSettingsSerializer(instance).data)


# =====================================================
# EXIT LISTS
# =====================================================

class ExitListByUserView(ListAPIView):
    """GET /exit/user/<user_id>/ — user sees ALL their own exit requests."""
    permission_classes = [IsAuthenticated]
    serializer_class   = ExitSerializer

    def get_queryset(self):
        close_expired_pending_exits()
        return (
            Exit.objects.select_related("user")
            .filter(user_id=self.kwargs["user_id"])
            .order_by("-created_at")
        )


class ExitList(ListAPIView):
    """GET /exit/all/ — admin view, all exits EXCEPT Draft."""
    permission_classes = [IsAuthenticated]
    serializer_class   = ExitAdminSerializer

    def get_queryset(self):
        close_expired_pending_exits()
        return (
            Exit.objects.select_related("user")
            .exclude(status="Draft")
            .order_by("-exit_date", "-status")
        )


class TMExitListView(APIView):
    """GET /exit/tm-list/ — TM / RM view."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        close_expired_pending_exits()
        all_exits = (
            Exit.objects
            .select_related("user")
            .exclude(status="Draft")
            .order_by("-exit_date")
        )
        own_exits = (
            Exit.objects
            .select_related("user")
            .filter(user=request.user)
            .order_by("-created_at")
        )
        return Response({
            "employee_exits": ExitAdminSerializer(all_exits, many=True).data,
            "own_exits":      ExitSerializer(own_exits, many=True).data,
        })


# =====================================================
# REMAINING EXIT BALANCE
# =====================================================

class RemainingExitBalance(RetrieveAPIView):
    """GET /exit/balance/<user_id>/ — return current exit balance."""
    permission_classes = [IsAuthenticated]

    def retrieve(self, request, *args, **kwargs):
        if (
            request.user.id != self.kwargs["user_id"]
            and not getattr(request.user, "is_staff", False)
        ):
            return _error_response(
                "forbidden",
                "You are not allowed to view this user's exit balance.",
                status_code=403,
            )

        user = get_object_or_404(User, id=self.kwargs["user_id"])
        return Response({
            "exit_balance": float(get_user_exit_balance(user)),
        })


# =====================================================
# CREATE EXIT — saves as Draft
# =====================================================

class ExitRequestView(APIView):
    """POST /exit/create/ — creates a new exit request as Draft."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        close_expired_pending_exits(Exit.objects.filter(user=request.user, status="Pending"))

        settings = _get_active_settings()
        if not settings:
            return Response(
                {
                    "error": "no_settings",
                    "message": "Exit settings are not configured. Please contact your administrator.",
                },
                status=400
            )

        serializer = CreateExitSerializer(
            data=request.data,
            context={"request": request, "settings": settings, "exit_user": request.user}
        )
        serializer.is_valid(raise_exception=True)

        exit_date       = serializer.validated_data["exit_date"]
        exit_start_time = serializer.validated_data["exit_start_time"]
        exit_end_time   = serializer.validated_data["exit_end_time"]
        duration_hours  = serializer.validated_data["duration_hours"]
        reason          = (serializer.validated_data.get("reason") or "").strip()

        exit_balance = get_user_exit_balance(request.user)
        if exit_balance <= Decimal("0"):
            today = date.today()
            has_approved_this_month = Exit.objects.filter(
                user=request.user,
                status="Approved",
                exit_date__year=today.year,
                exit_date__month=today.month,
            ).exists()
            if not has_approved_this_month:
                monthly_quota = Decimal(str(settings.monthlyQuota))
                set_user_exit_balance(request.user, monthly_quota)
                exit_balance = get_user_exit_balance(request.user)

        if exit_balance <= Decimal("0"):
            return Response(
                {
                    "error": "balance_zero",
                    "message": "Your exit balance is 0. You have no remaining exit hours this month.",
                },
                status=400
            )

        if exit_balance < Decimal(str(duration_hours)):
            return Response(
                {
                    "error": "insufficient_balance",
                    "message": (
                        f"Insufficient exit balance for {exit_date:%Y-%m-%d} "
                        f"from {exit_start_time.strftime('%H:%M')} to {exit_end_time.strftime('%H:%M')}. "
                        f"Available balance: {float(exit_balance):.2f}h. "
                        f"Requested duration: {duration_hours:.2f}h."
                    ),
                },
                status=400
            )

        has_leave_conflict, leave_status = check_leave_conflict_for_exit(
            request.user, exit_date
        )

        if has_leave_conflict:
            return _error_response(
                "leave_conflict",
                (
                    f"You have a {leave_status} leave request on {exit_date}. "
                    "You cannot create an exit request on this date."
                ),
                leave_status=leave_status,
                conflict_type="leave_conflict",
            )

        try:
            exit_req = serializer.save(
                user=request.user,
                settings=settings,
                duration_hours=duration_hours,
                status="Draft",
            )
        except Exception as e:
            return Response({"error": "create_failed", "message": str(e)}, status=400)

        return Response(
            {
                "message": "Exit request has been successfully created.",
                "exit": ExitSerializer(exit_req).data,
            },
            status=status.HTTP_201_CREATED
        )


# =====================================================
# SUBMIT EXIT — Draft → Pending
# =====================================================

class SubmitExitView(APIView):
    """POST /exit/submit/<id>/ — Draft → Pending, builds approver chain."""
    permission_classes = [IsAuthenticated]

    def post(self, request, id):
        close_expired_pending_exits(Exit.objects.filter(user=request.user, status="Pending"))

        exit_req = get_object_or_404(Exit, pk=id, user=request.user)

        if exit_req.status != "Draft":
            return Response(
                {
                    "error": "not_draft",
                    "message": "Only Draft exit requests can be submitted.",
                },
                status=400
            )

        settings = exit_req.settings or _get_active_settings()
        if not settings:
            return Response(
                {
                    "error": "no_settings",
                    "message": "Exit settings not found. Please contact your administrator.",
                },
                status=400
            )

        if is_exit_date_past(exit_req.exit_date):
            return Response(
                {
                    "error": "past_date",
                    "message": (
                        f"The exit date ({exit_req.exit_date}) has already passed. "
                        "You cannot submit a request for a past date. "
                        "Please delete this request and create a new one."
                    ),
                },
                status=400
            )

        has_leave_conflict, leave_status = check_leave_conflict_for_exit(
            request.user, exit_req.exit_date
        )
        if has_leave_conflict:
            return Response(
                {
                    "error": "leave_conflict",
                    "message": (
                        f"You have a {leave_status} leave request on {exit_req.exit_date}. "
                        "You cannot submit an exit request on a leave day."
                    ),
                },
                status=400
            )

        approved_overlap = Exit.objects.filter(
            user=request.user,
            status="Approved",
            exit_date=exit_req.exit_date,
            exit_start_time__lt=exit_req.exit_end_time,
            exit_end_time__gt=exit_req.exit_start_time,
        ).exclude(pk=exit_req.pk).order_by("exit_start_time").first()

        if approved_overlap:
            return Response(
                {
                    "error": "approved_time_overlap",
                    "message": (
                        "You already have an approved exit request during "
                        f"{_format_exit_slot(approved_overlap)}."
                    ),
                },
                status=400
            )

        pending_overlap = Exit.objects.filter(
            user=request.user,
            status="Pending",
            exit_date=exit_req.exit_date,
            exit_start_time__lt=exit_req.exit_end_time,
            exit_end_time__gt=exit_req.exit_start_time,
        ).exclude(pk=exit_req.pk).order_by("exit_start_time").first()

        if pending_overlap:
            return Response(
                {
                    "error": "pending_time_overlap",
                    "message": (
                        "You already have a pending exit request during "
                        f"{_format_exit_slot(pending_overlap)}."
                    ),
                },
                status=400
            )

        # ── Daily 2h hard cap — sum of Approved + Pending exits on same day ──
        DAILY_MAX_HOURS = Decimal("2.0")

        existing_hours = sum(
            Decimal(str(e.duration_hours))
            for e in Exit.objects.filter(
                user=request.user,
                exit_date=exit_req.exit_date,
                status__in=["Approved", "Pending"],
            ).exclude(pk=exit_req.pk)
        )
        total_day_hours = existing_hours + Decimal(str(exit_req.duration_hours))

        if total_day_hours > DAILY_MAX_HOURS:
            remaining = max(Decimal("0"), DAILY_MAX_HOURS - existing_hours)
            return Response(
                {
                    "error": "daily_limit_exceeded",
                    "message": (
                        f"Daily exit limit reached: max {float(DAILY_MAX_HOURS):.0f}h/day. "
                        f"Already submitted: {float(existing_hours):.2f}h. "
                        f"Remaining allowed: {float(remaining):.2f}h. "
                        f"Your request ({float(exit_req.duration_hours):.2f}h) exceeds this limit."
                    ),
                },
                status=400
            )

        exit_balance   = get_user_exit_balance(request.user)
        duration_hours = Decimal(str(exit_req.duration_hours))

        if exit_balance <= Decimal("0"):
            today = date.today()
            has_approved_this_month = Exit.objects.filter(
                user=request.user,
                status="Approved",
                exit_date__year=today.year,
                exit_date__month=today.month,
            ).exists()
            if not has_approved_this_month:
                monthly_quota = Decimal(str(settings.monthlyQuota))
                set_user_exit_balance(request.user, monthly_quota)
                exit_balance = get_user_exit_balance(request.user)

        if exit_balance <= Decimal("0"):
            return Response(
                {
                    "error": "balance_zero",
                    "message": (
                        "Your exit balance is 0h. "
                        "You have no remaining exit hours for this month."
                    ),
                },
                status=400
            )

        if exit_balance < duration_hours:
            return Response(
                {
                    "error": "insufficient_balance",
                    "message": (
                        f"You don't have enough balance. "
                        f"Available: {float(exit_balance):.2f}h — "
                        f"Requested: {float(duration_hours):.2f}h."
                    ),
                },
                status=400
            )

        # ── Resolve approver chain ────────────────────────────────────────────
        try:
            approver_entries = get_approvers_for_exit(request.user, settings)
        except Exception as e:
            return Response(
                {
                    "error": "approver_lookup_failed",
                    "message": f"Failed to resolve approvers: {str(e)}",
                },
                status=400
            )

        if not approver_entries:
            fallback_approver = (
                User.objects
                .select_related("role")
                .filter(status__iexact="Active")
                .exclude(pk=request.user.pk)
                .filter(
                    models_Q(role__name__iexact="Talent Manager")
                    | models_Q(role__name__iexact="Resource Manager")
                    | models_Q(role__name__iexact="Admin")
                )
                .first()
            )

            if fallback_approver:
                fallback_role = (
                    fallback_approver.role.name
                    if getattr(fallback_approver, "role", None)
                    else "Admin"
                )
                approver_entries = [(fallback_approver, fallback_role, 1)]
            else:
                try:
                    project_approvers     = get_approvers_from_projects(request.user)
                    has_project_approvers = bool(project_approvers["PM"] or project_approvers["SM"])
                    tm_users              = _get_users_for_role(settings.secondApprover)
                except Exception:
                    has_project_approvers = False
                    tm_users              = []

                if not has_project_approvers and not tm_users:
                    detail = (
                        f"No approvers could be found. "
                        f"You are not assigned to any project (no PM/SM), "
                        f"and no active users have the '{settings.secondApprover}' role. "
                        "Please contact your administrator."
                    )
                elif not tm_users:
                    detail = (
                        f"No active users have the '{settings.secondApprover}' role. "
                        "Please ask your administrator to assign this role to at least one user."
                    )
                else:
                    detail = (
                        "No approvers found. "
                        "Please check your project assignment and exit settings."
                    )

                return Response({"error": "no_approvers", "message": detail}, status=400)

        # ── Persist approver chain + flip status atomically ───────────────────
        from django.db import transaction as db_transaction

        try:
            with db_transaction.atomic():
                exit_req.approvers.all().delete()

                first_order = approver_entries[0][2]

                for approver_user, role_name, order in approver_entries:
                    approved_status = "Pending" if order == first_order else "Waiting"

                    ExitApprover.objects.create(
                        exit=exit_req,
                        user=approver_user,
                        role=role_name,
                        order=order,
                        approved=approved_status,
                    )

                exit_req.status       = "Pending"
                exit_req.submitted_on = timezone.now()
                exit_req.save(update_fields=["status", "submitted_on"])

        except Exception as e:
            return Response(
                {
                    "error": "submit_failed",
                    "message": f"Failed to submit exit request: {str(e)}",
                },
                status=400
            )

        return Response(
            {
                "message": "Exit request has been successfully submitted for approval.",
                "exit": ExitSerializer(exit_req).data,
            },
            status=status.HTTP_200_OK
        )


# =====================================================
# CANCEL EXIT  (employee — own Approved exits only)
# =====================================================

class CancelExitView(APIView):
    """POST /exit/cancel/<id>/ — employee cancels their own Approved exit."""
    permission_classes = [IsAuthenticated]

    def post(self, request, id):
        close_expired_pending_exits()

        exit_req = get_object_or_404(Exit, pk=id, user=request.user)

        if exit_req.status not in ("Approved",):
            return Response(
                {
                    "error": "not_approved",
                    "message": "Only Approved exit requests can be cancelled.",
                },
                status=400
            )

        if is_exit_period_started(exit_req.exit_date, exit_req.exit_start_time):
            return _error_response(
                "period_already_started",
                (
                    f"Exit request {exit_req.exit_id} cannot be cancelled because the period "
                    f"{exit_req.exit_date:%Y-%m-%d} from {exit_req.exit_start_time.strftime('%H:%M')} "
                    "has already started."
                ),
            )

        exit_req.status       = "Cancelled"
        exit_req.cancelled_on = timezone.now()
        exit_req.save()

        return Response({"message": "Exit request has been successfully cancelled."})


# =====================================================
# DELETE EXIT  (employee — own Draft exits only)
# =====================================================

class ExitDeleteView(DestroyAPIView):
    """DELETE /exit/delete/<id>/ — employee deletes their own Draft exit."""
    permission_classes = [IsAuthenticated]
    lookup_field     = 'pk'
    lookup_url_kwarg = 'id'

    def get_queryset(self):
        close_expired_pending_exits()
        return Exit.objects.filter(user=self.request.user, status="Draft")

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self.perform_destroy(instance)
        return Response({"message": "Exit request deleted successfully."}, status=200)


# =====================================================
# EDIT EXIT  (Draft only)
# =====================================================

class ExitUpdateView(APIView):
    """PUT/PATCH /exit/edit/<id>/ — edit a Draft exit request."""
    permission_classes = [IsAuthenticated]

    def put(self, request, id):
        close_expired_pending_exits()

        instance = get_object_or_404(Exit, pk=id, user=request.user)

        if instance.status != "Draft":
            return _error_response(
                "not_draft",
                (
                    f"Exit request {instance.exit_id} cannot be edited because its current "
                    f"status is '{instance.status}'. Only Draft exit requests can be edited."
                ),
            )

        settings = instance.settings or _get_active_settings()

        exit_date       = request.data.get("exit_date", str(instance.exit_date))
        exit_start_time = request.data.get("from_time") or request.data.get("exit_start_time")
        exit_end_time   = request.data.get("to_time")   or request.data.get("exit_end_time")
        reason          = (request.data.get("reason") or "").strip()

        if not exit_start_time or not exit_end_time:
            return _error_response(
                "missing_time_fields",
                "Both from_time and to_time are required to edit an exit request.",
            )

        from datetime import date as date_cls, time as time_cls
        try:
            from datetime import datetime as dt_cls
            exit_date       = dt_cls.strptime(str(exit_date), "%Y-%m-%d").date()
            exit_start_time = dt_cls.strptime(str(exit_start_time)[:5], "%H:%M").time()
            exit_end_time   = dt_cls.strptime(str(exit_end_time)[:5],   "%H:%M").time()
        except ValueError as exc:
            return _error_response(
                "invalid_datetime_format",
                f"Invalid date or time format: {exc}. Expected date YYYY-MM-DD and time HH:MM.",
            )

        if not is_current_month(exit_date):
            return _error_response(
                "outside_current_month",
                f"Exit request date {exit_date:%Y-%m-%d} is outside the current month.",
            )

        if exit_date < date_cls.today():
            return _error_response(
                "past_date",
                f"Exit request date {exit_date:%Y-%m-%d} is in the past and cannot be edited.",
            )

        if is_exit_period_started(exit_date, exit_start_time):
            return _error_response(
                "period_already_started",
                (
                    f"You cannot edit this exit request because the period "
                    f"{exit_date:%Y-%m-%d} from {exit_start_time.strftime('%H:%M')} "
                    "has already started."
                ),
            )

        if exit_end_time <= exit_start_time:
            return _error_response(
                "invalid_time_range",
                (
                    f"Invalid exit time range: start time is {exit_start_time.strftime('%H:%M')} "
                    f"and end time is {exit_end_time.strftime('%H:%M')}. "
                    "End time must be after start time."
                ),
            )

        new_duration = calculate_exit_duration_hours(exit_start_time, exit_end_time)

        if settings:
            min_hours = settings.minDurationPerExit / 60.0
            max_hours = settings.maxDurationPerExit

            if new_duration < min_hours:
                return _error_response(
                    "duration_below_minimum",
                    (
                        f"Exit duration is {new_duration:.2f}h for {exit_date:%Y-%m-%d} "
                        f"from {exit_start_time.strftime('%H:%M')} to {exit_end_time.strftime('%H:%M')}. "
                        f"Minimum allowed duration is {settings.minDurationPerExit} minute(s) "
                        f"({min_hours:.2f}h)."
                    ),
                )
            if new_duration > max_hours:
                return _error_response(
                    "duration_above_maximum",
                    (
                        f"Exit duration is {new_duration:.2f}h for {exit_date:%Y-%m-%d} "
                        f"from {exit_start_time.strftime('%H:%M')} to {exit_end_time.strftime('%H:%M')}. "
                        f"Maximum allowed duration is {max_hours:.2f}h."
                    ),
                )
            if settings.is_reason_required and not reason:
                return _error_response(
                    "reason_required",
                    "A reason is required to edit this exit request.",
                )

        serializer = CreateExitSerializer(
            instance,
            data={
                "exit_date":       str(exit_date),
                "exit_start_time": str(exit_start_time),
                "exit_end_time":   str(exit_end_time),
                "reason":          reason,
            },
            context={"request": request, "settings": settings, "exit_user": request.user},
            partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        instance.exit_date       = exit_date
        instance.exit_start_time = exit_start_time
        instance.exit_end_time   = exit_end_time
        instance.duration_hours  = Decimal(str(new_duration))
        instance.save(update_fields=[
            "exit_date", "exit_start_time", "exit_end_time", "duration_hours"
        ])
        instance.refresh_from_db()

        return Response(ExitSerializer(instance).data)

    def patch(self, request, id):
        return self.put(request, id)


# =====================================================
# APPROVAL FLOW
# =====================================================

class ExitApproverView(APIView):
    """
    GET  /exit/approvers/ — history list for THIS approver.
    PUT  /exit/approvers/ — approve or decline.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        close_expired_pending_exits()
        approvers = ExitApprover.objects.select_related(
            "exit", "exit__user"
        ).filter(
            user=request.user,
        ).exclude(
            approved="Waiting",
        ).order_by("-id")
        return Response(ExitApproverSerializer(approvers, many=True).data)

    def put(self, request):
        close_expired_pending_exits()

        approver = get_object_or_404(
            ExitApprover,
            pk=request.data["id"],
            user=request.user
        )

        if not approver.is_active or approver.approved != "Pending":
            return _error_response(
                "approval_step_inactive",
                (
                    f"This approval step cannot be updated because its current state is "
                    f"'{approver.approved}' and active={approver.is_active}."
                ),
            )

        new_status = request.data.get("status")
        if new_status not in ("Approved", "Declined"):
            return _error_response(
                "invalid_approval_status",
                "Invalid approval status. Allowed values are 'Approved' and 'Declined'.",
            )

        approver.approved      = new_status
        approver.decision      = request.data.get("decision", "")
        approver.decision_date = timezone.now()
        approver.save()

        return Response({"message": f"Exit request has been {new_status.lower()} successfully."})


# =====================================================
# ADMIN OVERRIDE
# =====================================================

class AdminExitOverrideView(APIView):
    """
    POST /exit/admin-override/<id>/ — admin approve/decline any Pending exit.
    Access: is_staff / is_superuser OR Admin / TM / RM role.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, id):
        close_expired_pending_exits()

        is_admin_or_tm = (
            getattr(request.user, "is_staff", False)
            or getattr(request.user, "is_superuser", False)
        )
        if not is_admin_or_tm:
            try:
                role_name = (request.user.role.name or "").strip().lower()
                is_admin_or_tm = (
                    "admin"            in role_name or
                    "talent manager"   in role_name or
                    "resource manager" in role_name or
                    role_name in ("tm", "rm")
                )
            except Exception:
                pass

        if not is_admin_or_tm:
            return _error_response(
                "forbidden",
                "You are not allowed to override exit requests.",
                status_code=403,
            )

        exit_req = get_object_or_404(Exit, pk=id)

        if exit_req.status != "Pending":
            return _error_response(
                "invalid_status_for_override",
                (
                    f"Exit request {exit_req.exit_id} cannot be overridden because its "
                    f"current status is '{exit_req.status}'. Only Pending requests can be overridden."
                ),
            )

        new_status = request.data.get("status")
        if new_status not in ("Approved", "Declined"):
            return _error_response(
                "invalid_override_status",
                "Invalid override status. Allowed values are 'Approved' and 'Declined'.",
            )

        exit_req.approvers.all().update(is_active=False)
        exit_req.status = new_status
        exit_req.save()

        return Response(
            {
                "message": f"Exit request has been {new_status.lower()} by admin.",
                "exit": ExitAdminSerializer(exit_req).data,
            },
            status=status.HTTP_200_OK,
        )


# =====================================================
# ADMIN CANCEL EXIT
# =====================================================

class AdminCancelExitView(APIView):
    """
    POST /exit/admin-cancel/<id>/
    Admin cancels any exit regardless of owner or status
    (sauf si déjà Cancelled ou Closed).
    Access: is_staff / is_superuser OR Admin / TM / RM role.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, id):
        close_expired_pending_exits()

        is_admin_or_tm = (
            getattr(request.user, "is_staff", False)
            or getattr(request.user, "is_superuser", False)
        )
        if not is_admin_or_tm:
            try:
                role_name = (request.user.role.name or "").strip().lower()
                is_admin_or_tm = (
                    "admin"            in role_name or
                    "talent manager"   in role_name or
                    "resource manager" in role_name or
                    role_name in ("tm", "rm")
                )
            except Exception:
                pass

        if not is_admin_or_tm:
            return _error_response(
                "forbidden",
                "You are not allowed to cancel exit requests as admin.",
                status_code=403,
            )

        exit_req = get_object_or_404(Exit, pk=id)

        if exit_req.status in ("Cancelled", "Closed"):
            return _error_response(
                "already_inactive",
                (
                    f"Exit request {exit_req.exit_id} cannot be cancelled because its "
                    f"current status is '{exit_req.status}'."
                ),
            )

        # Refund balance if Approved and balance was already deducted
        if exit_req.status == "Approved" and exit_req.balance_deducted:
            refund       = Decimal(str(exit_req.hours_deducted))
            user_balance = get_user_exit_balance(exit_req.user)
            set_user_exit_balance(exit_req.user, user_balance + refund)
            exit_req.hours_deducted   = Decimal("0")
            exit_req.balance_deducted = False

        exit_req.status       = "Cancelled"
        exit_req.cancelled_on = timezone.now()
        exit_req.approvers.all().update(is_active=False)
        exit_req.save()

        return Response({"message": "Exit request has been successfully cancelled."})


# =====================================================
# ADMIN DELETE EXIT
# =====================================================

class AdminDeleteExitView(APIView):
    """
    DELETE /exit/admin-delete/<id>/
    Admin permanently deletes any exit regardless of owner or status.
    Access: is_staff / is_superuser OR Admin / TM / RM role.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, id):
        close_expired_pending_exits()

        is_admin_or_tm = (
            getattr(request.user, "is_staff", False)
            or getattr(request.user, "is_superuser", False)
        )
        if not is_admin_or_tm:
            try:
                role_name = (request.user.role.name or "").strip().lower()
                is_admin_or_tm = (
                    "admin"            in role_name or
                    "talent manager"   in role_name or
                    "resource manager" in role_name or
                    role_name in ("tm", "rm")
                )
            except Exception:
                pass

        if not is_admin_or_tm:
            return _error_response(
                "forbidden",
                "You are not allowed to delete exit requests as admin.",
                status_code=403,
            )

        exit_req = get_object_or_404(Exit, pk=id)

        # Refund balance if Approved and balance was deducted before deleting
        if exit_req.status == "Approved" and exit_req.balance_deducted:
            refund       = Decimal(str(exit_req.hours_deducted))
            user_balance = get_user_exit_balance(exit_req.user)
            set_user_exit_balance(exit_req.user, user_balance + refund)

        exit_req.delete()

        return Response(
            {"message": "Exit request deleted successfully."},
            status=200,
        )


# =====================================================
# STATUS TRACKER
# =====================================================

class ExitStatusTrackerView(RetrieveAPIView):
    """GET /exit/tracker/<id>/ — side panel approver chain."""
    permission_classes = [IsAuthenticated]

    def get(self, request, id):
        close_expired_pending_exits()
        exit_req  = get_object_or_404(
            Exit.objects.prefetch_related("approvers__user"), pk=id
        )
        approvers = exit_req.approvers.all().order_by("order")

        return Response({
            "exit_id":      exit_req.exit_id,
            "status":       exit_req.status,
            "submitted_on": exit_req.submitted_on,
            "approvers":    ExitApproverDetailSerializer(approvers, many=True).data,
        })


# =====================================================
# ADMIN HEADER / DASHBOARD STATS
# =====================================================

class ExitAdminHeader(APIView):
    """GET /exit/header/ — dashboard stats for exits."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        close_expired_pending_exits()
        today = date.today()

        pending  = Exit.objects.filter(status="Pending").count()
        approved = Exit.objects.filter(status="Approved", exit_date=today).count()

        return JsonResponse({
            "pending_exits":  pending,
            "approved_today": approved,
        })


# =====================================================
# SEED DEFAULT EXIT SETTINGS
# =====================================================

class SeedExitSettings(APIView):
    """POST /exit/seed/ — create the default ExitSettings record."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        defaults = {
            "monthlyQuota":               4.0,
            "minDurationPerExit":         15.0,
            "maxDurationPerExit":         2.0,
            "firstApprover":              "PM/SM",
            "secondApprover":             "Talent Manager",
            "finalApprover":              "Resource Manager",
            "requiredReason":             "Yes - Mandatory",
            "autoDeclineOnQuotaExceeded": "Yes - Automatic decline",
            "rolloverUnusedHours":        "No - Reset monthly",
            "isActive":                   True,
        }
        obj, created = ExitSettings.objects.update_or_create(
            name="Default Exit Settings",
            defaults=defaults,
        )
        return Response({
            "message":  "Exit settings seeded.",
            "created":  created,
            "settings": ExitSettingsSerializer(obj).data,
        })


# =====================================================
# CROSS-MODULE: Leave submit → cancel conflicting exits
# =====================================================

def cancel_exits_conflicting_with_leave(user, leave_start, leave_end):
    """
    When a leave is submitted, cancel any Pending or Approved exit requests
    that fall within the leave date range. Refund their exit balance hours.
    """
    conflicting_exits = get_conflicting_exits_for_leave(user, leave_start, leave_end)

    cancelled_ids = []
    for exit_req in conflicting_exits:
        if exit_req.status == "Approved" and exit_req.balance_deducted:
            refund = Decimal(str(exit_req.hours_deducted))
            set_user_exit_balance(user, get_user_exit_balance(user) + refund)
            exit_req.hours_deducted   = Decimal("0")
            exit_req.balance_deducted = False

        exit_req.status       = "Cancelled"
        exit_req.cancelled_on = timezone.now()
        exit_req.approvers.all().update(is_active=False)
        exit_req.save(update_fields=[
            "status", "cancelled_on", "balance_deducted", "hours_deducted"
        ])
        cancelled_ids.append(exit_req.exit_id)

    return cancelled_ids