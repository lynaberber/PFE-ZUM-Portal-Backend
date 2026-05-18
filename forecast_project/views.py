from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from django.db.models import Q, Count
from forecast_allocation.models import  ForecastAllocation   

from .models import ForecastProject, ForecastProjectFiles, ForecastProjectMember, Project
from .serializers import (
    ForecastProjectSerializer,
    GetForecastProjectsSerializer,
    GetForecastProjectSerializer,
    GetAllForecastProjectSerializer,
    UpdateForecastProjectSerializer,
    UpdateForecastProjectManagerSerializer,
    UpdateForecastScrumMasterSerializer,
    UpdateForecastProjectTeamSerializer,
    UpdateForecastProjectStatusSerializer,
    GetForecastProjectByUserSerializer,
    GetForecastProjectByCreatorSerializer,
    GetForecastProjectWithCustomerSerializer,
    GetForecastProjectByCreatorWithAssignedToSerializer,
    GetForecastProjectAllTeamSerializer,
    DashboardForecastProjects,
    ForecastProjectFileSerializer,
    FilesForecastProjectSerializer,
)

from authentication.models import User
from project.models import ProjectFiles, ProjectMember


class ForecastProjectListCreateView(generics.ListCreateAPIView):
    queryset = ForecastProject.objects.all()
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return ForecastProjectSerializer
        return GetForecastProjectsSerializer

    def get_queryset(self):
        return ForecastProject.objects.select_related(
            'customer', 'project_manager', 'scrum_master', 'converted_project'
        ).prefetch_related('assigned_to', 'files').order_by('-created_at')
        orphaned_ids = qs.filter(
            status=ForecastProject.STATUS_CONVERTED,
            converted_project__isnull=True
        ).values_list('id', flat=True)

        if orphaned_ids:
            ForecastProject.objects.filter(id__in=list(orphaned_ids)).update(
                status=ForecastProject.STATUS_PROSPECT
            )
            qs = ForecastProject.objects.select_related(
                'customer', 'project_manager', 'scrum_master', 'converted_project'
            ).prefetch_related('assigned_to', 'files').order_by('-created_at')

        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)

        if serializer.is_valid():
            self.perform_create(serializer)
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        print("\n========== FORECAST PROJECT ERRORS ==========")
        print(serializer.errors)
        print("DATA RECEIVED:", request.data)
        print("=============================================\n")

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class ForecastProjectDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ForecastProject.objects.all()
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return UpdateForecastProjectSerializer
        return GetForecastProjectSerializer

    def get_queryset(self):
        return ForecastProject.objects.select_related(
            'customer', 'project_manager', 'scrum_master', 'converted_project'
        ).prefetch_related('assigned_to', 'files')


class UpdateForecastProjectStatusView(generics.UpdateAPIView):
    queryset = ForecastProject.objects.all()
    serializer_class = UpdateForecastProjectStatusSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['put', 'patch']


class ConvertForecastToProjectView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        forecast_project = get_object_or_404(ForecastProject, pk=pk)

        if forecast_project.status == ForecastProject.STATUS_CONVERTED:
            return Response({'error': 'Already converted'}, status=400)

        real_project = Project.objects.create(
            name=forecast_project.name,
            description=forecast_project.description,
            starter_at=forecast_project.starter_at,
            end_date=forecast_project.end_date,
            abbreviation=forecast_project.abbreviation,
            customer=forecast_project.customer,
            project_manager=forecast_project.project_manager,
            scrum_master=forecast_project.scrum_master,
            status='Active',
            external_pm=forecast_project.external_pm or None,
            external_sm=forecast_project.external_sm or None,
            converted_project_id=forecast_project,
        )

        real_project.assigned_to.set(forecast_project.assigned_to.all())
        for forecast_membership in ForecastProjectMember.objects.filter(project=forecast_project):
            ProjectMember.objects.filter(
                project=real_project,
                employee=forecast_membership.employee,
            ).update(position=forecast_membership.position)


        for forecast_file in forecast_project.files.all():
            ProjectFiles.objects.create(project=real_project, file=forecast_file.file)

        forecast_project.status = ForecastProject.STATUS_CONVERTED
        forecast_project.converted_project = real_project
        forecast_project.save()

        return Response({
            'message': 'Forecast project successfully converted',
            'forecast_project_id': forecast_project.id,
            'real_project_id': real_project.id,
        }, status=status.HTTP_201_CREATED)

class ForecastProjectTeamView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        project = get_object_or_404(
            ForecastProject.objects.select_related(
                'project_manager', 'scrum_master'
            ).prefetch_related('assigned_to'),
            pk=pk
        )
        serializer = GetForecastProjectAllTeamSerializer(project)
        return Response(serializer.data)

    def put(self, request, pk):
        project = get_object_or_404(ForecastProject, pk=pk)

        serializer = UpdateForecastProjectTeamSerializer(
            project, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(GetForecastProjectSerializer(project).data)


class RemoveForecastProjectTeamMemberView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk, user_id):
        project = get_object_or_404(ForecastProject, pk=pk)
        user    = get_object_or_404(User, pk=user_id)

        ForecastProjectMember.objects.filter(
            project=project, employee=user
        ).delete()

        return Response(GetForecastProjectSerializer(project).data)


class UpdateForecastProjectManagerView(generics.UpdateAPIView):
    queryset = ForecastProject.objects.all()
    serializer_class = UpdateForecastProjectManagerSerializer
    permission_classes = [IsAuthenticated]

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(GetForecastProjectSerializer(instance).data)


class UpdateForecastScrumMasterView(generics.UpdateAPIView):
    queryset = ForecastProject.objects.all()
    serializer_class = UpdateForecastScrumMasterSerializer
    permission_classes = [IsAuthenticated]

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(GetForecastProjectSerializer(instance).data)


class ForecastProjectFilesListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        files = ForecastProjectFiles.objects.filter(forecast_project_id=pk)
        serializer = FilesForecastProjectSerializer(files, many=True)
        return Response(serializer.data)

    def post(self, request, pk):
        project = get_object_or_404(ForecastProject, pk=pk)

        if 'file' not in request.FILES:
            return Response({'error': 'No file provided'}, status=400)

        file_obj = ForecastProjectFiles.objects.create(
            forecast_project=project,
            file=request.FILES['file']
        )

        serializer = ForecastProjectFileSerializer(file_obj)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ForecastProjectFileDeleteView(generics.DestroyAPIView):
    queryset = ForecastProjectFiles.objects.all()
    permission_classes = [IsAuthenticated]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.file:
            instance.file.delete()
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ForecastProjectsByStatusView(generics.ListAPIView):
    serializer_class = GetAllForecastProjectSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ForecastProject.objects.filter(status=self.kwargs['status'])


class ForecastProjectsByCustomerView(generics.ListAPIView):
    serializer_class = GetForecastProjectWithCustomerSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ForecastProject.objects.filter(customer_id=self.kwargs['customer_id'])


class ForecastProjectsByUserView(generics.ListAPIView):
    serializer_class = GetForecastProjectByUserSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        uid = self.kwargs['user_id']
        return ForecastProject.objects.filter(
            Q(assigned_to__id=uid) |
            Q(project_manager_id=uid) |
            Q(scrum_master_id=uid)
        ).distinct()


class ForecastProjectsByCreatorView(generics.ListAPIView):
    serializer_class = GetForecastProjectByCreatorSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ForecastProject.objects.filter(project_manager_id=self.kwargs['user_id'])


class ForecastProjectsDashboardView(generics.ListAPIView):
    serializer_class = DashboardForecastProjects
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ForecastProject.objects.select_related(
            'project_manager'
        ).order_by('-created_at')


class ForecastProjectsStatisticsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        total      = ForecastProject.objects.count()
        prospects  = ForecastProject.objects.filter(status=ForecastProject.STATUS_PROSPECT).count()
        converted  = ForecastProject.objects.filter(status=ForecastProject.STATUS_CONVERTED).count()
        by_customer = ForecastProject.objects.values('customer__name').annotate(count=Count('id'))

        return Response({
            'total_forecasts':   total,
            'prospects':         prospects,
            'converted':         converted,
            'conversion_rate':   round((converted / total * 100), 2) if total else 0,
            'by_customer':       list(by_customer),
        })
    
class CheckForecastAllocationView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        project = get_object_or_404(ForecastProject, pk=pk)
        members = ForecastProjectMember.objects.filter(project=project).select_related('employee')

        if not members.exists():
            return Response(
                {'all_allocated': False, 'missing_members': []},
                status=status.HTTP_200_OK
            )

        missing = []
        for membership in members:
            emp = membership.employee
            has_allocation = ForecastAllocation.objects.filter(
                forecast_project_member=membership
            ).exists()
            if not has_allocation:
                missing.append({
                    'id': emp.id,
                    'name': f"{emp.firstname} {emp.lastname}"
                })

        return Response({
            'all_allocated': len(missing) == 0,
            'missing_members': missing
        }, status=status.HTTP_200_OK)