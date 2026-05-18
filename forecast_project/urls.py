from django.urls import path
from . import views

urlpatterns = [


    path('forecast-projects/', 
         views.ForecastProjectListCreateView.as_view()),

    path('forecast-projects/<int:pk>/', 
         views.ForecastProjectDetailView.as_view()),



    path('forecast-projects/<int:pk>/status/', 
         views.UpdateForecastProjectStatusView.as_view()),

    path('forecast-projects/<int:pk>/convert/', 
         views.ConvertForecastToProjectView.as_view()),



    path('forecast-projects/<int:pk>/team/', 
         views.ForecastProjectTeamView.as_view()),      # GET / PUT

    path('forecast-projects/<int:pk>/team/<int:user_id>/', 
         views.RemoveForecastProjectTeamMemberView.as_view()),  # DELETE

    path('forecast-projects/<int:pk>/manager/', 
         views.UpdateForecastProjectManagerView.as_view()),

    path('forecast-projects/<int:pk>/scrum-master/', 
         views.UpdateForecastScrumMasterView.as_view()),



    path('forecast-projects/<int:pk>/files/', 
         views.ForecastProjectFilesListView.as_view()),      # GET / POST

    path('forecast-projects/files/<int:pk>/', 
         views.ForecastProjectFileDeleteView.as_view()),     # DELETE

    

    path('forecast-projects/status/<str:status>/', 
         views.ForecastProjectsByStatusView.as_view()),

    path('forecast-projects/customer/<int:customer_id>/', 
         views.ForecastProjectsByCustomerView.as_view()),

    path('forecast-projects/user/<int:user_id>/', 
         views.ForecastProjectsByUserView.as_view()),

    path('forecast-projects/creator/<int:user_id>/', 
         views.ForecastProjectsByCreatorView.as_view()),



    path('forecast-projects/dashboard/', 
         views.ForecastProjectsDashboardView.as_view()),

    path('forecast-projects/statistics/', 
         views.ForecastProjectsStatisticsView.as_view()),
    path('forecast-projects/<int:pk>/check-allocation/',
         views.CheckForecastAllocationView.as_view())
]
