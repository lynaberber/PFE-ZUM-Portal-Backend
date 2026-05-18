from rest_framework import serializers
from .models import LeaveType, Leave, LeaveApprover
from datetime import timedelta
from .utils import calculate_business_days

# =====================================================
# SETTINGS SERIALIZERS
# =====================================================

class LeaveTypeSerializer(serializers.ModelSerializer):
    """GET → populate settings form"""
    class Meta:
        model  = LeaveType
        fields = "__all__"


class LeaveTypeUpdateSerializer(serializers.ModelSerializer):
    """UPDATE settings"""
    class Meta:
        model  = LeaveType
        fields = [
            "minDays", "maxDays",
            "firstApprover", "secondApprover", "finalApprover",
            "noticePeriod", "deadlineTime", "isActive",
        ]
        extra_kwargs = {f: {"required": False} for f in [
            "minDays", "maxDays",
            "firstApprover", "secondApprover", "finalApprover",
            "noticePeriod", "deadlineTime", "isActive",
        ]}

    def validate(self, data):
        min_days = data.get("minDays")
        max_days = data.get("maxDays")
        if min_days is not None and max_days is not None:
            if max_days != 0 and max_days < min_days:
                raise serializers.ValidationError(
                    "maxDays must be greater than minDays, or 0 (unlimited)."
                )
        return data


# =====================================================
# LEAVE SERIALIZERS
# =====================================================

class LeaveSerializer(serializers.ModelSerializer):
    """
    Full read serializer — used for GET responses.
    ✅ FDD: includes leave_id, half_day, duration, additional_information,
            submitted_on, cancelled_on, recovery_flag, application_date
    ✅ step 6: deadline_time exposed so the frontend can enforce cancellation
               deadline without hardcoding anything — value comes from
               LeaveType.deadlineTime set in the settings table.
    """
    recovery_flag    = serializers.ReadOnlyField()
    application_date = serializers.ReadOnlyField()
    leave_type       = serializers.CharField(source="type.name", read_only=True)
    status           = serializers.CharField(source="effective_status", read_only=True)

    # ── step 6: cancellation deadline from LeaveType settings ────────────
    deadline_time = serializers.SerializerMethodField()

    def get_deadline_time(self, obj):
        """
        Returns the cancellation deadline time for this leave's type as 'HH:MM',
        or null if the type has no deadline configured.
        """
        if obj.type and obj.type.deadlineTime:
            return obj.type.deadlineTime.strftime('%H:%M')
        return None

    class Meta:
        model  = Leave
        fields = [
            "id",
            "leave_id",
            "user",
            "type",
            "leave_type",
            "deadline_time",
            "leave_start",
            "leave_end",
            "number_of_days",
            "half_day",
            "duration",
            "use_recovery_balance",
            "recovery_flag",
            "reason",
            "additional_information",
            "status",
            "balance_deducted",
            "application_date",
            "created_at",
            "submitted_on",
            "cancelled_on",
            "reopened_on",
            "reopen_reason",
            "custom_duration",
        ]
        read_only_fields = [
            "status",
            "created_at",
            "leave_id",
            "submitted_on",
            "cancelled_on",
            "reopened_on",
            "reopen_reason",
            "balance_deducted",
            "number_of_days",
        ]



class CreateLeaveSerializer(serializers.ModelSerializer):

    class Meta:
        model = Leave
        fields = [
            "type",
            "leave_start",
            "leave_end",
            "half_day",
            "duration",
            "custom_duration",   # optional precise duration in days (e.g. 1.75, 0.25)
            "use_recovery_balance",
            "reason",
            "additional_information",
        ]

    def validate(self, data):

        request = self.context.get("request")
        user = request.user

        leave_start = data.get("leave_start")
        leave_end = data.get("leave_end")
        leave_type = data.get("type")
        half_day = data.get("half_day", False)
        duration = data.get("duration")
        custom_duration = data.get("custom_duration")  # may be None

        if not leave_start or not leave_end or not leave_type:
            return data

        # date validation
        if leave_end < leave_start:
            raise serializers.ValidationError(
                "End date cannot be before start date."
            )

        # ✅ FDD: Half day must have duration
        if half_day and not duration:
            raise serializers.ValidationError(
                "Duration (Morning or Evening) is required for half day leave."
            )

        # ── auto-calculated days (ignoring custom_duration) ───────────────────
        auto_days = calculate_business_days(leave_start, leave_end, half_day)

        # ── custom_duration validation ────────────────────────────────────────
        # Rules:
        #   • Must be a positive multiple of 0.25
        #   • Must be ≤ auto_calculated_days (cannot exceed the date range)
        #   • Must be ≥ 0.25 (minimum quarter-day)
        if custom_duration is not None:
            if custom_duration <= 0:
                raise serializers.ValidationError(
                    "Custom duration must be greater than 0."
                )
            if round(custom_duration % 0.25, 10) != 0:
                raise serializers.ValidationError(
                    "Custom duration must be a multiple of 0.25 days (quarter-day increments). "
                    "e.g. 0.25, 0.5, 0.75, 1.0, 1.25 …"
                )
            if custom_duration > auto_days:
                raise serializers.ValidationError(
                    f"Custom duration ({custom_duration} day(s)) exceeds the number of working days "
                    f"between the selected dates ({auto_days} day(s)). "
                    f"Please enter a value ≤ {auto_days}."
                )

        # The effective number_of_days used for min/max checks and storage
        duration_days = custom_duration if custom_duration is not None else auto_days

        min_days = leave_type.minDays
        max_days = leave_type.maxDays

        if duration_days < min_days:
            raise serializers.ValidationError(
                f"Minimum duration for '{leave_type.name}' is {min_days} day(s)."
            )

        if max_days != 0 and duration_days > max_days:
            raise serializers.ValidationError(
                f"Maximum duration for '{leave_type.name}' is {max_days} day(s)."
            )

        # ✅ FDD: emergency reason required
        if "emergency" in leave_type.name.lower() and not data.get("reason"):
            raise serializers.ValidationError(
                "Reason is required for Emergency leave."
            )

        # When editing an existing leave, exclude it from all conflict checks
        current_pk = self.instance.pk if self.instance else None

        # ── overlap: no Approved leave on same dates ──────────────────────────
        overlap_qs = Leave.objects.filter(
            user=user,
            status="Approved",
            leave_start__lt=leave_end,
            leave_end__gt=leave_start
        )
        if current_pk:
            overlap_qs = overlap_qs.exclude(pk=current_pk)

        if overlap_qs.exists():
            raise serializers.ValidationError(
                "You already have an approved leave during this period."
            )

        # ── At CREATE time: only block Pending overlaps ──────────────────────
        same_type_pending_qs = Leave.objects.filter(
            user=user,
            status="Pending",
            type=leave_type,
        )
        if current_pk:
            same_type_pending_qs = same_type_pending_qs.exclude(pk=current_pk)

        if same_type_pending_qs.exists():
            raise serializers.ValidationError(
                "You already have a submitted (Pending) request for this leave type. "
                "Please wait until it is approved or declined."
            )

        # Store effective days so the view can pick it up without recalculating
        data["number_of_days"] = duration_days

        return data


    def create(self, validated_data):
        days = validated_data.pop("number_of_days")
        leave = Leave.objects.create(
            number_of_days=days,
            **validated_data
        )
        return leave


# =====================================================
# ADMIN / APPROVER LIST SERIALIZER
# =====================================================

class LeaveAdminSerializer(serializers.ModelSerializer):
    """
    Used in approver/admin views — shows employee name.
    ✅ FDD 5.2: "Missing Field Employee Name for approver view"
    ✅ approver_names: list of "Name (Decision)" strings for hover cards in admin stats.
    """
    user_name      = serializers.SerializerMethodField()
    leave_type     = serializers.CharField(source="type.name", read_only=True)
    recovery_flag  = serializers.ReadOnlyField()
    application_date = serializers.ReadOnlyField()
    approver_names = serializers.SerializerMethodField()
    status         = serializers.CharField(source="effective_status", read_only=True)

    def get_user_name(self, obj):
        firstname = getattr(obj.user, "firstname", "") or ""
        lastname  = getattr(obj.user, "lastname",  "") or ""
        return f"{firstname} {lastname}".strip()

    def get_approver_names(self, obj):
        """
        Returns list of "Name (Decision)" strings for approvers who have
        already made a decision (Approved or Declined).
        Used by the admin stats hover cards to show who approved/declined.
        """
        approvers = obj.approvers.filter(
            approved__in=["Approved", "Declined"]
        ).select_related("user").order_by("order")
        names = []
        for a in approvers:
            fn   = getattr(a.user, "firstname", "") or ""
            ln   = getattr(a.user, "lastname",  "") or ""
            full = f"{fn} {ln}".strip()
            if full:
                names.append(f"{full} ({a.approved})")
        return names

    class Meta:
        model  = Leave
        fields = [
            "id",
            "leave_id",
            "user",
            "user_name",
            "leave_type",
            "leave_start",
            "leave_end",
            "number_of_days",
            "half_day",
            "duration",
            "use_recovery_balance",
            "recovery_flag",
            "reason",
            "additional_information",
            "status",
            "application_date",
            "submitted_on",
            "cancelled_on",
            "reopened_on",
            "reopen_reason",
            "approver_names",
        ]



class LeaveApproverSerializer(serializers.ModelSerializer):
    """
    FDD 5.2: Approver list view — includes nested leave object with employee name.
    """
    leave = LeaveAdminSerializer(read_only=True)

    class Meta:
        model  = LeaveApprover
        fields = [
            "id",
            "leave",
            "user",
            "role",
            "order",
            "approved",
            "decision",
            "decision_date",
            "is_active",
        ]


# =====================================================
# STATUS TRACKER SERIALIZER
# =====================================================

class LeaveApproverDetailSerializer(serializers.ModelSerializer):
    """
    ✅ FDD 5.6: Status Tracker — each approver line with decision + date.
    """
    approver_name = serializers.SerializerMethodField()

    def get_approver_name(self, obj):
        firstname = getattr(obj.user, "firstname", "") or ""
        lastname  = getattr(obj.user, "lastname",  "") or ""
        return f"{firstname} {lastname}".strip()

    class Meta:
        model  = LeaveApprover
        fields = [
            "id",
            "approver_name",
            "role",
            "order",
            "approved",
            "decision",
            "decision_date",
            "is_active",
        ]
