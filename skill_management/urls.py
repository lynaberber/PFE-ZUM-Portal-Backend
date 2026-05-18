from django.urls import path
from skill_management import views

urlpatterns = [

    # ── Skills ────────────────────────────────────────────────────────────────

    path('skills/',
         views.SkillViewSet.as_view({'get': 'list', 'post': 'create'}),
         name='skill-list'),

    path('skills/<int:pk>/',
         views.SkillViewSet.as_view({'get': 'retrieve', 'patch': 'partial_update', 'delete': 'destroy'}),
         name='skill-detail'),

    path('skills/families/',
         views.SkillViewSet.as_view({'get': 'families'}),
         name='skill-families'),

    # ── Job Families ──────────────────────────────────────────────────────────

    path('job-families/',
         views.JobFamilyViewSet.as_view({'get': 'list', 'post': 'create'}),
         name='job-family-list'),

    path('job-families/<int:pk>/',
         views.JobFamilyViewSet.as_view({'get': 'retrieve', 'patch': 'partial_update', 'delete': 'destroy'}),
         name='job-family-detail'),

    path('job-families/departments/',
         views.JobFamilyViewSet.as_view({'get': 'departments'}),
         name='job-family-departments'),

    path('job-families/<int:pk>/levels/',
         views.JobFamilyViewSet.as_view({'get': 'levels'}),
         name='job-family-levels'),

    # ── Skill Matrices ────────────────────────────────────────────────────────

    path('matrices/',
         views.SkillMatrixViewSet.as_view({'get': 'list', 'post': 'create'}),
         name='matrix-list'),

    path('matrices/<int:pk>/',
         views.SkillMatrixViewSet.as_view({'get': 'retrieve', 'patch': 'update', 'delete': 'destroy'}),
         name='matrix-detail'),

]