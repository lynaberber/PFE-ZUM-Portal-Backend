from django.urls import path
from .views import TTListByUserView, RemainingTT, TTRequestView, TTUpdateView, TTDeleteView, TTList, EmployeeWRPlansView, WorkRemoteSettingsView, TTAdminHeaderView, WRScopeUsersView

urlpatterns = [
    path('<int:user_id>', TTListByUserView.as_view(), name='tt_list_by_user'),
    path('remain/<int:user_id>', RemainingTT.as_view(), name='tt_user'),
    path('create/', TTRequestView.as_view(), name='create_tt'),
    path('edit/<int:id>', TTUpdateView.as_view(), name='update_tt'),
    path('delete/<int:id>', TTDeleteView.as_view(), name='delete_tt'),
    path('', TTList.as_view(), name='tt_list'),
    path('ttapprovers/<user_id>', EmployeeWRPlansView.as_view(), name='employee_wr_plans'),
    path('settings/', WorkRemoteSettingsView.as_view(), name='work_remote_settings'),
    path('header', TTAdminHeaderView.as_view(), name='tt_admin_header'),
    path('scope-users/', WRScopeUsersView.as_view(), name='wr_scope_users'),
]
