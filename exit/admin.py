from django.contrib import admin
from .models import ExitSettings, Exit, ExitApprover


@admin.register(ExitSettings)
class ExitSettingsAdmin(admin.ModelAdmin):
    list_display = [
        "name", "weeklyQuota", "minDurationPerExit",
        "maxDurationPerExit", "firstApprover", "secondApprover",
        "finalApprover", "requiredReason", "autoDeclineOnQuotaExceeded",
        "rolloverUnusedHours", "isActive",
    ]


@admin.register(Exit)
class ExitAdmin(admin.ModelAdmin):
    list_display = [
        "exit_id", "user", "exit_date",
        "exit_start_time", "exit_end_time", "duration_hours",
        "status", "balance_deducted", "created_at",
    ]
    list_filter  = ["status", "exit_date"]
    search_fields = ["exit_id", "user__firstname", "user__lastname"]


@admin.register(ExitApprover)
class ExitApproverAdmin(admin.ModelAdmin):
    list_display = [
        "exit", "user", "role", "order",
        "approved", "decision_date", "is_active",
    ]