from datetime import date

from rest_framework import serializers

from .models import Exit, ExitApprover, ExitSettings
from .utils import (
    calculate_exit_duration_hours,
    is_current_month,
    is_exit_period_started,
)


def _format_exit_slot(exit_obj):
    return (
        f"{exit_obj.exit_date:%Y-%m-%d} "
        f"from {exit_obj.exit_start_time.strftime('%H:%M')} "
        f"to {exit_obj.exit_end_time.strftime('%H:%M')}"
    )


class ExitSettingsSerializer(serializers.ModelSerializer):
    weeklyQuota = serializers.FloatField(source="monthlyQuota")

    class Meta:
        model = ExitSettings
        fields = [
            "id",
            "name",
            "weeklyQuota",
            "minDurationPerExit",
            "maxDurationPerExit",
            "firstApprover",
            "secondApprover",
            "finalApprover",
            "requiredReason",
            "autoDeclineOnQuotaExceeded",
            "rolloverUnusedHours",
            "isActive",
        ]


class ExitSettingsUpdateSerializer(serializers.ModelSerializer):
    weeklyQuota = serializers.FloatField(source="monthlyQuota", required=False)

    class Meta:
        model = ExitSettings
        fields = [
            "name",
            "weeklyQuota",
            "minDurationPerExit",
            "maxDurationPerExit",
            "firstApprover",
            "secondApprover",
            "finalApprover",
            "requiredReason",
            "autoDeclineOnQuotaExceeded",
            "rolloverUnusedHours",
            "isActive",
        ]
        extra_kwargs = {
            field: {"required": False}
            for field in [
                "name",
                "minDurationPerExit",
                "maxDurationPerExit",
                "firstApprover",
                "secondApprover",
                "finalApprover",
                "requiredReason",
                "autoDeclineOnQuotaExceeded",
                "rolloverUnusedHours",
                "isActive",
            ]
        }

    def validate(self, data):
        min_dur = data.get("minDurationPerExit")
        max_dur = data.get("maxDurationPerExit")

        if min_dur is not None and min_dur <= 0:
            raise serializers.ValidationError(
                "Minimum duration must be greater than 0 minutes."
            )

        if max_dur is not None and max_dur <= 0:
            raise serializers.ValidationError(
                "Maximum duration must be greater than 0 hours."
            )

        if min_dur is not None and max_dur is not None:
            min_hours = min_dur / 60.0
            if min_hours >= max_dur:
                raise serializers.ValidationError(
                    "Maximum duration must be greater than the minimum duration."
                )

        quota = data.get("monthlyQuota")
        if quota is not None and quota <= 0:
            raise serializers.ValidationError(
                "Monthly quota must be greater than 0."
            )

        return data


class ExitSerializer(serializers.ModelSerializer):
    application_date = serializers.ReadOnlyField()
    status = serializers.CharField(source="effective_status", read_only=True)

    class Meta:
        model = Exit
        fields = [
            "id",
            "exit_id",
            "user",
            "settings",
            "exit_date",
            "exit_start_time",
            "exit_end_time",
            "duration_hours",
            "reason",
            "additional_information",
            "status",
            "balance_deducted",
            "hours_deducted",
            "application_date",
            "created_at",
            "submitted_on",
            "cancelled_on",
        ]
        read_only_fields = [
            "exit_id",
            "status",
            "created_at",
            "submitted_on",
            "cancelled_on",
            "balance_deducted",
            "hours_deducted",
            "duration_hours",
        ]


class CreateExitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Exit
        fields = [
            "exit_date",
            "exit_start_time",
            "exit_end_time",
            "reason",
            "additional_information",
        ]

    def validate(self, data):
        request = self.context.get("request")
        user = self.context.get("exit_user") or request.user
        settings = self.context.get("settings")

        exit_date = data.get("exit_date")
        exit_start_time = data.get("exit_start_time")
        exit_end_time = data.get("exit_end_time")
        reason = (data.get("reason") or "").strip()

        if not exit_date or not exit_start_time or not exit_end_time:
            return data

        if not is_current_month(exit_date):
            raise serializers.ValidationError(
                "Exit requests can only be created for dates within the current month."
            )

        if exit_date < date.today():
            raise serializers.ValidationError(
                "Exit requests cannot be created for past dates."
            )

        if is_exit_period_started(exit_date, exit_start_time):
            raise serializers.ValidationError(
                "You cannot create or edit an exit request for a period that has already started."
            )

        if exit_end_time <= exit_start_time:
            raise serializers.ValidationError(
                "Exit end time must be after start time."
            )

        duration_hours = calculate_exit_duration_hours(exit_start_time, exit_end_time)
        if duration_hours <= 0:
            raise serializers.ValidationError(
                "Exit duration must be greater than 0."
            )

        if settings:
            min_hours = settings.minDurationPerExit / 60.0
            max_hours = settings.maxDurationPerExit

            if duration_hours < min_hours:
                raise serializers.ValidationError(
                    f"Minimum exit duration is {settings.minDurationPerExit} minute(s) ({min_hours:.2f}h). "
                    f"Your request is {duration_hours:.2f}h."
                )

            if duration_hours > max_hours:
                raise serializers.ValidationError(
                    f"Maximum exit duration is {max_hours}h. Your request is {duration_hours:.2f}h."
                )

            if settings.is_reason_required and not reason:
                raise serializers.ValidationError(
                    "A reason is required for exit requests."
                )

        current_pk = self.instance.pk if self.instance else None

        approved_conflict_qs = Exit.objects.filter(
            user=user,
            status="Approved",
            exit_date=exit_date,
            exit_start_time__lt=exit_end_time,
            exit_end_time__gt=exit_start_time,
        )
        if current_pk:
            approved_conflict_qs = approved_conflict_qs.exclude(pk=current_pk)

        approved_conflict = approved_conflict_qs.order_by("exit_start_time").first()
        if approved_conflict:
            raise serializers.ValidationError(
                "You already have an approved exit request during "
                f"{_format_exit_slot(approved_conflict)}."
            )

        pending_conflict_qs = Exit.objects.filter(
            user=user,
            status="Pending",
            exit_date=exit_date,
            exit_start_time__lt=exit_end_time,
            exit_end_time__gt=exit_start_time,
        )
        if current_pk:
            pending_conflict_qs = pending_conflict_qs.exclude(pk=current_pk)

        pending_conflict = pending_conflict_qs.order_by("exit_start_time").first()
        if pending_conflict:
            raise serializers.ValidationError(
                "You already have a pending exit request during "
                f"{_format_exit_slot(pending_conflict)}."
            )

        # ── Daily 2h hard cap (Approved + Pending + this request) ────────────
        DAILY_MAX_HOURS = 2.0

        existing_hours_qs = Exit.objects.filter(
            user=user,
            exit_date=exit_date,
            status__in=["Approved", "Pending"],
        )
        if current_pk:
            existing_hours_qs = existing_hours_qs.exclude(pk=current_pk)

        existing_hours = sum(
            float(e.duration_hours) for e in existing_hours_qs
        )
        total_hours = existing_hours + float(duration_hours)

        if total_hours > DAILY_MAX_HOURS:
            remaining = max(0.0, DAILY_MAX_HOURS - existing_hours)
            raise serializers.ValidationError(
                f"Daily exit limit reached (max {DAILY_MAX_HOURS}h/day). "
                f"You have already used {existing_hours:.2f}h on {exit_date}. "
                f"Remaining allowed: {remaining:.2f}h. "
                f"Your request ({duration_hours:.2f}h) exceeds this limit."
            )

        data["duration_hours"] = duration_hours
        return data

    def create(self, validated_data):
        duration_hours = validated_data.pop("duration_hours")
        return Exit.objects.create(duration_hours=duration_hours, **validated_data)


class ExitAdminSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()
    application_date = serializers.ReadOnlyField()
    approver_names = serializers.SerializerMethodField()
    status = serializers.CharField(source="effective_status", read_only=True)

    def get_user_name(self, obj):
        firstname = getattr(obj.user, "firstname", "") or ""
        lastname = getattr(obj.user, "lastname", "") or ""
        return f"{firstname} {lastname}".strip()

    def get_approver_names(self, obj):
        approvers = (
            obj.approvers.filter(approved__in=["Approved", "Declined"])
            .select_related("user")
            .order_by("order")
        )
        names = []
        for approver in approvers:
            firstname = getattr(approver.user, "firstname", "") or ""
            lastname = getattr(approver.user, "lastname", "") or ""
            full_name = f"{firstname} {lastname}".strip()
            if full_name:
                names.append(f"{full_name} ({approver.approved})")
        return names

    class Meta:
        model = Exit
        fields = [
            "id",
            "exit_id",
            "user",
            "user_name",
            "exit_date",
            "exit_start_time",
            "exit_end_time",
            "duration_hours",
            "reason",
            "additional_information",
            "status",
            "balance_deducted",
            "application_date",
            "submitted_on",
            "cancelled_on",
            "approver_names",
        ]


class ExitApproverSerializer(serializers.ModelSerializer):
    exit = ExitAdminSerializer(read_only=True)

    class Meta:
        model = ExitApprover
        fields = [
            "id",
            "exit",
            "user",
            "role",
            "order",
            "approved",
            "decision",
            "decision_date",
            "is_active",
        ]


class ExitApproverDetailSerializer(serializers.ModelSerializer):
    approver_name = serializers.SerializerMethodField()

    def get_approver_name(self, obj):
        firstname = getattr(obj.user, "firstname", "") or ""
        lastname = getattr(obj.user, "lastname", "") or ""
        return f"{firstname} {lastname}".strip()

    class Meta:
        model = ExitApprover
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