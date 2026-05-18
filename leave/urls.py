from django.urls import path
from .views import (
    # settings
    LeaveTypeListView,
    UpdateLeaveTypeView,

    # lists
    LeaveListByUserView,
    LeaveList,
    TMLeaveListView,

    # balance
    RemainingLeaves,

    # CRUD + workflow
    LeaveRequestView,
    SubmitLeaveView,
    CancelLeaveView,
    ReopenLeaveView,
    LeaveUpdateView,
    LeaveDeleteView,

    # approval
    LeaveApproverView,

    # admin override
    AdminLeaveOverrideView,

    # tracker
    LeaveStatusTrackerView,

    # dashboard
    LeaveAdminHeader,

    # seed
    SeedLeaveTypes,

    # debug
    DebugApproversView,
)

urlpatterns = [

    # ── SETTINGS ─────────────────────────────────────────────
    path('leave-types/', LeaveTypeListView.as_view(), name='leave-types'),
    path('leave-types/<int:id>/', UpdateLeaveTypeView.as_view(), name='leave-type-update'),

    # ── LEAVE LISTS ──────────────────────────────────────────
    path('all/', LeaveList.as_view(), name='leave-list'),  # admin: all except Draft
    path('user/<int:user_id>/', LeaveListByUserView.as_view(), name='leave-list-user'),
    path('tm-list/', TMLeaveListView.as_view(), name='leave-list-tm'),

    # ── BALANCE ──────────────────────────────────────────────
    path('remain/<int:user_id>/', RemainingLeaves.as_view(), name='leave-balance'),

    # ── CREATE / SUBMIT / CANCEL / EDIT / DELETE ─────────────
    path('create/', LeaveRequestView.as_view(), name='leave-create'),
    path('submit/<int:id>/', SubmitLeaveView.as_view(), name='leave-submit'),
    path('cancel/<int:id>/', CancelLeaveView.as_view(), name='leave-cancel'),
    path('reopen/<int:id>/', ReopenLeaveView.as_view(), name='leave-reopen'),
    path('edit/<int:id>/', LeaveUpdateView.as_view(), name='leave-edit'),
    path('delete/<int:id>/', LeaveDeleteView.as_view(), name='leave-delete'),

    # ── APPROVALS ────────────────────────────────────────────
    path('leaveapprovers/', LeaveApproverView.as_view(), name='leave-approvers'),

    # ── ADMIN OVERRIDE ───────────────────────────────────────
    path('admin-override/<int:id>/', AdminLeaveOverrideView.as_view(), name='leave-admin-override'),

    # ── STATUS TRACKER ───────────────────────────────────────
    path('tracker/<int:id>/', LeaveStatusTrackerView.as_view(), name='leave-tracker'),

    # ── DASHBOARD ────────────────────────────────────────────
    path('header/', LeaveAdminHeader.as_view(), name='leave-dashboard-header'),

    # ── SEED ─────────────────────────────────────────────────
    path('seed/', SeedLeaveTypes.as_view(), name='seed-leave-types'),

    # ── TEMP DEBUG ──────────────────────────────────────────────────────────
    path('debug-approvers/<int:leave_id>/', DebugApproversView.as_view(), name='debug-approvers'),
]
# ── TEMP DEBUG (remove after fixing) ─────────────────────────────────────────
# Import inline to avoid touching the import block at top