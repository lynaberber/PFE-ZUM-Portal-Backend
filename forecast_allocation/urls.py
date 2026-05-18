from django.urls import path
from .views import (
    ForecastAllocationListCreateView,
    ForecastAllocationDetailView,
    ForecastAllocationByProjectView,
    ForecastAllocationByEmployeeView,
    ProspectProjectsListView,
    AllocatableEmployeesListView,
    ProjectEmployeesView,         
    NormalHoursPreviewView,
    ForecastGlobalOverviewView,
    ForecastByProjectDetailView,
    ForecastMonthlyCalendarView,
    ForecastAllocationByMonthView,
    AllocationInsightsCompareView,
)
urlpatterns = [
    # ── CRUD ──────────────────────────────────────────────────────────────────
    path(
        'forecast-allocations/',
        ForecastAllocationListCreateView.as_view(),
        name='forecast-allocation-list-create',
    ),
    path(
        'forecast-allocations/<int:pk>/',
        ForecastAllocationDetailView.as_view(),
        name='forecast-allocation-detail',
    ),

    # ── Legacy filtered lists ─────────────────────────────────────────────────
    path(
        'forecast-allocations/project/<int:project_id>/',
        ForecastAllocationByProjectView.as_view(),
        name='forecast-allocations-by-project',
    ),
    path(
        'forecast-allocations/employee/<int:employee_id>/',
        ForecastAllocationByEmployeeView.as_view(),
        name='forecast-allocations-by-employee',
    ),
    path(
        'forecast-allocations/month/<int:year>/<int:month>/',
        ForecastAllocationByMonthView.as_view(),
        name='forecast-allocations-by-month',
    ),

    # ── Reference data ────────────────────────────────────────────────────────
    path(
        'forecast-allocations/preview-normal-hours/',
        NormalHoursPreviewView.as_view(),
        name='forecast-allocations-preview-normal-hours',
    ),
    path(
        'forecast-allocations/prospect-projects/',
        ProspectProjectsListView.as_view(),
        name='forecast-allocations-prospect-projects',
    ),
    path(
        'forecast-allocations/allocatable-employees/',
        AllocatableEmployeesListView.as_view(),
        name='forecast-allocations-allocatable-employees',
    ),
    path(
        'forecast-allocations/project-employees/<int:project_id>/',
        ProjectEmployeesView.as_view(),
        name='forecast-allocations-project-employees',      
    ),

    # ──  Tab views ────────────────────────────────────────────────────────
    path(
        'forecast-allocations/global-overview/',
        ForecastGlobalOverviewView.as_view(),
        name='forecast-allocations-global-overview',
    ),
    path(
        'forecast-allocations/by-project-detail/<int:project_id>/',
        ForecastByProjectDetailView.as_view(),
        name='forecast-allocations-by-project-detail',
    ),
    path(
        'forecast-allocations/monthly-calendar/',
        ForecastMonthlyCalendarView.as_view(),
        name='forecast-allocations-monthly-calendar',
    ),

    # ── Insights ──────────────────────────────────────────────────────────────
    path(
        'forecast-allocations/compare/',
        AllocationInsightsCompareView.as_view(),
        name='forecast-allocation-insights-compare',
    ),
]