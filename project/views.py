from rest_framework.generics import CreateAPIView, ListAPIView, RetrieveUpdateDestroyAPIView, UpdateAPIView
from .models import Project, ProjectFiles, ProjectMember
from .serializers import (
    FilesProjectSerializer,
    GetProjectByUserSerilaizer,
    GetProjectsSerilaizer,
    ProjectFileSerializer,
    ProjectSerilaizer,
    GetProjectSerilaizer,
    UpdateProjectSerilaizer,
    GetAllProjectSerilaizer,
    GetProjectBycreatorSerilaizer,
    GetProjectBycreatorWithAffectedToSerilaizer,
    UpdateProjectManagerSerializer,
    UpdateProjectTeamSerializer,
    UpdateScrumMasterSerializer,
    GetProjectAllTeamSerilaizer,
    GetProjectWithCustomerSerilaizer,
    _sync_assigned_to,
)
from rest_framework.parsers import MultiPartParser, FormParser
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from authentication.models import User
from authentication.serializers import UserAssginedToProjectSerializer
from rest_framework.decorators import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, BasePermission
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404


# ── Permission helpers ────────────────────────────────────────────────────────

# Roles allowed to  (create / update / delete) projects.
_WRITE_ROLES = {'Admin', 'Resource Manager'}

# Roles allowed to see ALL projects .
_READ_ALL_ROLES = {'Admin', 'Resource Manager', 'Talent Manager'}


def _user_role(request) -> str:
    try:
        return request.user.role.name
    except AttributeError:
        return ''


class IsProjectWriter(BasePermission):
    message = 'You do not have permission to create, edit or delete projects.'

    def has_permission(self, request, view):
        return _user_role(request) in _WRITE_ROLES


# ── Auto-expire helper ────────────────────────────────────────────────────────

def _expire_projects():
    today = timezone.now().date()
    Project.objects.filter(
        end_date__lt=today,
        status=Project.ETAT_ACTIVE
    ).update(status=Project.ETAT_INACTIVE)


# ── File views ────────────────────────────────────────────────────────────────

class CreateProject(CreateAPIView):
    permission_classes = [IsAuthenticated, IsProjectWriter]
    parser_classes     = [MultiPartParser, FormParser]
    serializer_class   = ProjectSerilaizer
    queryset           = Project.objects.all()

    def perform_create(self, serializer):
        assigned_to_ids = self.request.data.getlist('assigned_to', [])
        project_instance = serializer.save()
        if assigned_to_ids:
            _sync_assigned_to(project_instance, [int(i) for i in assigned_to_ids])


class DeleteFileAPIView(APIView):
    permission_classes = [IsAuthenticated, IsProjectWriter]

    def delete(self, request, file_id):
        try:
            with transaction.atomic():
                file_to_delete = ProjectFiles.objects.get(id=file_id)
                file_to_delete.file.delete()
                file_to_delete.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        except ProjectFiles.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)


class UploadFileAPIView(APIView):
    permission_classes = [IsAuthenticated, IsProjectWriter]

    def post(self, request, project_id, format=None):
        try:
            project = Project.objects.get(id=project_id)
        except Project.DoesNotExist:
            return Response({'error': 'Project not found'}, status=status.HTTP_404_NOT_FOUND)

        if 'file' not in request.FILES:
            return Response({'error': 'No file uploaded'}, status=status.HTTP_400_BAD_REQUEST)

        uploaded_files = request.FILES.getlist('file')
        data_list      = [{'project': project.id, 'file': file} for file in uploaded_files]

        serializer = ProjectFileSerializer(data=data_list, many=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ── List / detail views ───────────────────────────────────────────────────────

class ListProject(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class   = GetProjectSerilaizer

    def get_queryset(self):
        _expire_projects()         
        return Project.objects.select_related(
            'project_manager', 'scrum_master', 'customer'
        ).prefetch_related(
            Prefetch(
                'assigned_to',
                queryset=User.objects.only('id', 'email', 'firstname', 'lastname', 'profile_photo')
            )
        ).order_by('-status', '-id')


class updateDestroyProjectApiView(RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
    queryset           = Project.objects.all()
    serializer_class   = UpdateProjectSerilaizer
    lookup_field       = "id"

    def _check_write(self, request):
        if _user_role(request) not in _WRITE_ROLES:
            return Response(
                {'detail': 'You do not have permission to modify projects.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def put(self, request, *args, **kwargs):
        denied = self._check_write(request)
        if denied:
            return denied

        project_instance = self.get_object()
        serializer = self.get_serializer(project_instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if 'status' in request.data:
            project_instance.status = request.data['status']
            project_instance.save()
        self.perform_update(serializer)
        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
            denied = self._check_write(request)
            if denied:
                return denied

            from forecast_project.models import ForecastProject   

            instance = self.get_object()

            ForecastProject.objects.filter(
                converted_project=instance,
                status=ForecastProject.STATUS_CONVERTED
            ).update(
                status=ForecastProject.STATUS_PROSPECT,
                converted_project=None
            )

            return super().destroy(request, *args, **kwargs)

class UpdateProjectManagerAPIView(UpdateAPIView):
    permission_classes = [IsAuthenticated, IsProjectWriter]
    queryset           = Project.objects.all()
    serializer_class   = UpdateProjectManagerSerializer
    lookup_field       = "id"

    def update(self, request, *args, **kwargs):
        partial    = kwargs.pop('partial', False)
        instance   = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        instance.project_manager = serializer.validated_data.get('project_manager')
        instance.save()
        return Response(serializer.data)


class UpdateScrumMasterAPIView(UpdateAPIView):
    permission_classes = [IsAuthenticated, IsProjectWriter]
    queryset           = Project.objects.all()
    serializer_class   = UpdateScrumMasterSerializer
    lookup_field       = "id"

    def update(self, request, *args, **kwargs):
        partial    = kwargs.pop('partial', False)
        instance   = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        instance.scrum_master = serializer.validated_data.get('scrum_master')
        instance.save()
        return Response(serializer.data)


class UpdateProjectTeamAPIView(APIView):
    permission_classes = [IsAuthenticated, IsProjectWriter]

    def put(self, request, project_id):
        project    = get_object_or_404(Project, pk=project_id)
        serializer = UpdateProjectTeamSerializer(data=request.data)
        if serializer.is_valid():
            _sync_assigned_to(project, serializer.validated_data.get('team_members', []))
            return Response({'message': 'Project team updated successfully'}, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class DeleteProjectMemberAPIView(APIView):
    permission_classes = [IsAuthenticated, IsProjectWriter]

    def delete(self, request, project_id):
        project   = get_object_or_404(Project, pk=project_id)
        member_id = request.query_params.get('member_id')

        deleted, _ = ProjectMember.objects.filter(
            project=project, employee_id=member_id
        ).delete()

        if deleted:
            serializer = ProjectSerilaizer(project)
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(
            {'error': 'Member is not assigned to this project'},
            status=status.HTTP_400_BAD_REQUEST,
        )


class getProjectApiView(RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
    queryset           = Project.objects.all()
    serializer_class   = GetProjectsSerilaizer
    lookup_field       = "id"

    def get_object(self):
        _expire_projects()
        return super().get_object()


class getAllProjectTeamApiView(RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
    queryset           = Project.objects.all()
    serializer_class   = GetProjectAllTeamSerilaizer
    lookup_field       = "id"


class GetProjectByCreatorWithaffectedTo(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class   = GetProjectBycreatorWithAffectedToSerilaizer

    def get_queryset(self):
        q = Project.objects.values().filter(manager=self.kwargs['id'])
        t = q['assigned_to']
        return q


class ListProjectByCustomer(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class   = GetProjectSerilaizer

    def get_queryset(self):
        customer_id = self.kwargs.get('customer_id')
        return Project.objects.filter(customer_id=customer_id).order_by('-status', '-id')


class ListProjectWithCustomer(ListAPIView):
    authentication_classes = []
    serializer_class       = GetProjectWithCustomerSerilaizer

    def get_queryset(self):
        return Project.objects.all().order_by('-status', '-id')


class ProjectsByEmployeeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id, format=None):
        _expire_projects()
        employee = get_object_or_404(User, id=employee_id)

        all_projects = Project.objects.filter(
            Q(project_manager=employee) |
            Q(assigned_to__id=employee_id) |
            Q(scrum_master=employee)
        ).distinct().order_by('-status', '-id')

        serializer = GetProjectByUserSerilaizer(all_projects, many=True, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class ProjectEmployeesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id)
        users   = project.assigned_to.all()
        serializer = UserAssginedToProjectSerializer(users, many=True)
        return Response(serializer.data)


class ProjectFilesByProjectId(APIView):
    def get(self, request, project_id):
        files      = ProjectFiles.objects.filter(project_id=project_id)
        serializer = FilesProjectSerializer(files, many=True, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)