from django.urls import path
from .views import (
    # settings
    ExitSettingsListView,
    UpdateExitSettingsView,

    # lists
    ExitListByUserView,
    ExitList,
    TMExitListView,

    # balance
    RemainingExitBalance,

    # CRUD + workflow
    ExitRequestView,
    SubmitExitView,
    CancelExitView,
    ExitUpdateView,
    ExitDeleteView,

    # approval
    ExitApproverView,

    # admin override / cancel / delete
    AdminExitOverrideView,
    AdminCancelExitView,
    AdminDeleteExitView,

    # tracker
    ExitStatusTrackerView,

    # dashboard
    ExitAdminHeader,

    # seed
    SeedExitSettings,
)

urlpatterns = [

    # ── SETTINGS ─────────────────────────────────────────────
    path('settings/',          ExitSettingsListView.as_view(),   name='exit-settings'),
    path('settings/<int:id>/', UpdateExitSettingsView.as_view(), name='exit-settings-update'),

    # ── EXIT LISTS ───────────────────────────────────────────
    path('all/',                ExitList.as_view(),              name='exit-list'),
    path('user/<int:user_id>/', ExitListByUserView.as_view(),    name='exit-list-user'),
    path('tm-list/',            TMExitListView.as_view(),        name='exit-list-tm'),

    # ── BALANCE ──────────────────────────────────────────────
    path('balance/<int:user_id>/', RemainingExitBalance.as_view(), name='exit-balance'),

    # ── CREATE / SUBMIT / CANCEL / EDIT / DELETE (employee) ──
    path('create/',          ExitRequestView.as_view(),  name='exit-create'),
    path('submit/<int:id>/', SubmitExitView.as_view(),   name='exit-submit'),
    path('cancel/<int:id>/', CancelExitView.as_view(),   name='exit-cancel'),
    path('edit/<int:id>/',   ExitUpdateView.as_view(),   name='exit-edit'),
    path('delete/<int:id>/', ExitDeleteView.as_view(),   name='exit-delete'),

    # ── APPROVALS ────────────────────────────────────────────
    path('approvers/', ExitApproverView.as_view(), name='exit-approvers'),

    # ── ADMIN OVERRIDE / CANCEL / DELETE ─────────────────────
    path('admin-override/<int:id>/', AdminExitOverrideView.as_view(), name='exit-admin-override'),
    path('admin-cancel/<int:id>/',   AdminCancelExitView.as_view(),   name='exit-admin-cancel'),
    path('admin-delete/<int:id>/',   AdminDeleteExitView.as_view(),   name='exit-admin-delete'),

    # ── STATUS TRACKER ───────────────────────────────────────
    path('tracker/<int:id>/', ExitStatusTrackerView.as_view(), name='exit-tracker'),

    # ── DASHBOARD ────────────────────────────────────────────
    path('header/', ExitAdminHeader.as_view(), name='exit-dashboard-header'),

    # ── SEED ─────────────────────────────────────────────────
    path('seed/', SeedExitSettings.as_view(), name='seed-exit-settings'),
]