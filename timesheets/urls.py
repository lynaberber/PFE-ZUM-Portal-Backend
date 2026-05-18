from django.urls import path
from timesheets import views

urlpatterns = [
    path('<int:id>/',views.TimesheetAPI.as_view(),name='timesheet_api'),
    path('',views.TimesheetAPI.as_view(),name='timesheet_api'),
    path('projectid/<int:project_id>',views.TimesheetListAPIView.as_view(),name='GetTimesheetByProject'),
    # path('csv',views.CSVAPI.as_view(),name='TimesheetCSV'),
    # path('excel/<int:year>/<str:month>/<int:employee_id>',views.ExcelAPI.as_view(),name='TimesheetEXCEL'),
    # path('excel',views.ExcelAPI.as_view(),name='TimesheetEXCEL'),
    path('employee-timesheets/', views.EmployeeTimesheetsAPI.as_view(), name='employee-timesheets'),
    path('timesheets/', views.AllTimesheetsAPI.as_view(), name='all_timesheets'),
    path('filter/<int:project_id>/<int:employee_id>/<int:month>/<int:year>', views.FilteredTimesheetAPIView.as_view(), name='filtered-timesheets'),
    
    # Global Overview + Heatmap  →  ?month=07&year=2025&project_id=3  (all optional)
    path('allocation-overview/',views.AllocationOverviewAPI.as_view(),name='allocation-overview'),

    # By Project tab  →  ?month=07&year=2025  (both optional)
    path('project-allocation/<int:project_id>/',views.ProjectAllocationAPI.as_view(),name='project-allocation'),

    # Calendar View tab  →  ?month=07&year=2025&project_id=3  (all optional)
    path('employee-calendar/<int:employee_id>/',views.EmployeeCalendarAPI.as_view(),name='employee-calendar'),
    path('heatmap/',views.AllocationHeatmapAPI.as_view(),name='heatmap'),
]


