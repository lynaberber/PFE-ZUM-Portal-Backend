from rest_framework import viewsets, status, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db.models import Prefetch
from django.db import IntegrityError

from .models import Skill, JobFamily, JobLevel, SkillMatrix, SkillMatrixEntry
from .serializers import (
    SkillSerializer,
    JobFamilyListSerializer,
    JobFamilyWriteSerializer,
    SkillMatrixReadSerializer,
    SkillMatrixWriteSerializer,
)


# ── Permission helper ──────────────────────────────────────────────────────────

ALLOWED_ROLES = {'Admin', 'Talent Manager', 'Resource Manager'}


def has_skill_management_access(user):
    role = getattr(getattr(user, 'role', None), 'name', None)
    return role in ALLOWED_ROLES


class SkillManagementPermission(IsAuthenticated):

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return has_skill_management_access(request.user)


# ── Master Skill Library ───────────────────────────────────────────────────────

class SkillViewSet(viewsets.ModelViewSet):

    serializer_class   = SkillSerializer
    permission_classes = [SkillManagementPermission]
    filter_backends    = [filters.SearchFilter, filters.OrderingFilter]
    search_fields      = ['skill_name', 'skill_family', 'description']
    ordering_fields    = ['skill_name', 'skill_family', 'created_at']
    ordering           = ['skill_family', 'skill_name']

    def get_queryset(self):
        qs = Skill.objects.prefetch_related('matrix_entries')

        skill_family = self.request.query_params.get('skill_family')
        if skill_family:
            qs = qs.filter(skill_family__iexact=skill_family)

        skill_name = self.request.query_params.get('skill_name')
        if skill_name:
            qs = qs.filter(skill_name__iexact=skill_name)

        return qs

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.matrix_entries.exists():
            return Response(
                {
                    'detail': (
                        f'"{instance.skill_name}" is linked to '
                        f'{instance.matrix_entries.values("matrix_id").distinct().count()} '
                        'matrix/matrices and cannot be deleted. '
                        'Remove it from all matrices first.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        self.perform_destroy(instance)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['get'], url_path='families')
    def families(self, request):
        """GET /skills/families/ — distinct skill family names for filter dropdowns."""
        families = (
            Skill.objects.values_list('skill_family', flat=True)
            .distinct()
            .order_by('skill_family')
        )
        return Response(sorted(set(families)))


# ── Job Family ─────────────────────────────────────────────────────────────────

class JobFamilyViewSet(viewsets.ModelViewSet):

    permission_classes = [SkillManagementPermission]
    filter_backends    = [filters.SearchFilter, filters.OrderingFilter]
    search_fields      = ['name', 'department']
    ordering_fields    = ['name', 'department', 'created_at']
    ordering           = ['name']

    def get_queryset(self):
        qs = JobFamily.objects.prefetch_related(
            Prefetch('levels', queryset=JobLevel.objects.order_by('order', 'experience_years')),
            'matrices',
        )

        department = self.request.query_params.get('department')
        if department:
            qs = qs.filter(department__iexact=department)

        status_filter = self.request.query_params.get('status')
        if status_filter == 'Active':
            qs = qs.filter(matrices__isnull=False).distinct()
        elif status_filter == 'Draft':
            qs = qs.filter(matrices__isnull=True)

        return qs

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return JobFamilyWriteSerializer
        return JobFamilyListSerializer

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.matrices.exists():
            return Response(
                {
                    'detail': (
                        f'"{instance.name}" is Active and linked to '
                        f'{instance.matrices.count()} matrix/matrices. '
                        'It cannot be deleted. Remove all matrices first.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        self.perform_destroy(instance)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['get'], url_path='departments')
    def departments(self, request):
        depts = (
            JobFamily.objects.exclude(department='')
            .values_list('department', flat=True)
            .distinct()
            .order_by('department')
        )
        return Response(sorted(set(depts)))

    @action(detail=True, methods=['get'], url_path='levels')
    def levels(self, request, pk=None):
        """GET /job-families/{id}/levels/ — career levels for this family."""
        job_family = self.get_object()
        levels = job_family.levels.order_by('order', 'experience_years')
        from .serializers import JobLevelSerializer
        return Response(JobLevelSerializer(levels, many=True).data)


# ── Skill Matrix ───────────────────────────────────────────────────────────────

class SkillMatrixViewSet(viewsets.ModelViewSet):

    permission_classes = [SkillManagementPermission]
    filter_backends    = [filters.OrderingFilter]
    ordering_fields    = ['job_family__name', 'job_level__order', 'created_at']
    ordering           = ['job_family__name', 'job_level__order']

    def get_queryset(self):
        qs = SkillMatrix.objects.select_related(
            'job_family', 'job_level'
        ).prefetch_related(
            Prefetch(
                'skill_entries',
                queryset=SkillMatrixEntry.objects.select_related('skill')
                         .order_by('skill__skill_family', 'skill__skill_name'),
            )
        )

        job_family_id = self.request.query_params.get('job_family')
        if job_family_id:
            qs = qs.filter(job_family_id=job_family_id)

        job_level_id = self.request.query_params.get('job_level')
        if job_level_id:
            qs = qs.filter(job_level_id=job_level_id)

        return qs

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return SkillMatrixWriteSerializer
        return SkillMatrixReadSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            instance = serializer.save()
        except IntegrityError:
            return Response(
                {'detail': 'A matrix for this job family and career level already exists.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        read_serializer = SkillMatrixReadSerializer(instance, context=self.get_serializer_context())
        return Response(read_serializer.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        instance   = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        read_serializer = SkillMatrixReadSerializer(instance, context=self.get_serializer_context())
        return Response(read_serializer.data)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self.perform_destroy(instance)
        return Response(status=status.HTTP_204_NO_CONTENT)