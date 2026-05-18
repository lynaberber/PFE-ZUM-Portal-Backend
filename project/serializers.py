import os
from rest_framework import serializers
from datetime import datetime
from urllib.parse import urlparse, unquote

from customers.serializers import CustomerPhotoSerilaizer, CustomerProjectSerilaizer
from .models import Project, ProjectFiles, ProjectMember
from authentication.serializers import (
    Registerserilaizer,
    UserAssginedToProjectSerializer,
    userSerializer,
    userSerializerWithImage,
    UserSerializer,
)
from authentication.models import User
from customers.models import Customer
from customers.serializers import CustomerSerilaizer, CustomerSerilaizer2
from task.models import Task
from forecast_project.models import ForecastProject


# ─── helper ───────────────────────────────────────────────────────────────────

def _sync_assigned_to(project, users):
    incoming_ids = {u.pk if hasattr(u, 'pk') else int(u) for u in users}

    # add / keep
    for user in users:
        uid = user.pk if hasattr(user, 'pk') else int(user)
        ProjectMember.objects.get_or_create(
            project=project,
            employee_id=uid,
        )

    # remove
    ProjectMember.objects.filter(
        project=project
    ).exclude(employee_id__in=incoming_ids).delete()


# ─── File serializers ─────────────────────────────────────────────────────────

class ProjectFileSerializer(serializers.ModelSerializer):
    file_size = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectFiles
        fields = ['id', 'file', 'project', 'file_size', 'file_name']

    def get_file_size(self, obj):
        if obj.file and hasattr(obj.file, 'size'):
            return obj.file.size
        return None

    def get_file_name(self, obj):
        if obj.file:
            url_path = urlparse(obj.file.url).path
            return unquote(url_path.split('/')[-1])
        return None


class FilesProjectSerializer(serializers.ModelSerializer):
    file_size = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectFiles
        fields = ['id', 'file', 'file_size', 'file_name']

    def get_file_size(self, obj):
        if obj.file and hasattr(obj.file, 'size'):
            return obj.file.size
        return None

    def get_file_name(self, obj):
        if obj.file:
            url_path = urlparse(obj.file.url).path
            return unquote(url_path.split('/')[-1])
        return None


# ─── Custom field ─────────────────────────────────────────────────────────────

class CustomPrimaryKeyRelatedField(serializers.PrimaryKeyRelatedField):
    def to_internal_value(self, data):
        try:
            return super().to_internal_value(data)
        except (TypeError, ValueError):
            queryset = self.get_queryset()
            try:
                return queryset.get(pk=data)
            except queryset.model.DoesNotExist:
                self.fail('does_not_exist', pk_value=data)


# ─── Create serializer ────────────────────────────────────────────────────────

class ProjectSerilaizer(serializers.ModelSerializer):
    files          = ProjectFileSerializer(many=True, read_only=True)
    uploaded_files = serializers.ListField(
        child=serializers.FileField(), allow_empty=True, required=False
    )
    assigned_to = CustomPrimaryKeyRelatedField(queryset=User.objects.all(), many=True)
    customer    = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())

    external_pm = serializers.EmailField(required=False, allow_null=True, allow_blank=True)
    external_sm = serializers.EmailField(required=False, allow_null=True, allow_blank=True)

    is_converted = serializers.BooleanField(read_only=True)

    class Meta:
        model  = Project
        fields = [
            'name', 'description', 'starter_at', 'project_manager', 'scrum_master',
            'assigned_to', 'end_date', 'id', 'customer', 'files', 'uploaded_files',
            'abbreviation', 'converted_project_id', 'is_converted',
            'external_pm', 'external_sm',
        ]

    def create(self, validated_data):
        uploaded_files = validated_data.pop("uploaded_files", [])
        assigned_to    = validated_data.pop("assigned_to", [])
        project        = Project.objects.create(**validated_data)

        for file in uploaded_files:
            ProjectFiles.objects.create(project=project, file=file)

        _sync_assigned_to(project, assigned_to)

        return project


# ─── Read serializers ─────────────────────────────────────────────────────────

class GetProjectsSerilaizer(serializers.ModelSerializer):
    project_manager = userSerializerWithImage(required=True)
    scrum_master    = userSerializerWithImage(required=True)
    assigned_to     = userSerializerWithImage(many=True)
    customer        = CustomerProjectSerilaizer(required=True)

    class Meta:
        model  = Project
        fields = [
            'name', 'description', 'status', 'starter_at',
            'project_manager', 'scrum_master', 'assigned_to',
            'end_date', 'id', 'customer', 'abbreviation',
            'external_pm', 'external_sm',
        ]
        depth = 1


class GetProjectSerilaizer(serializers.ModelSerializer):
    project_manager = userSerializerWithImage(required=True)
    scrum_master    = userSerializerWithImage(required=True)
    assigned_to     = userSerializerWithImage(many=True)
    customer        = CustomerProjectSerilaizer(required=True)

    class Meta:
        model  = Project
        fields = [
            'name', 'description', 'status', 'starter_at',
            'project_manager', 'scrum_master', 'assigned_to',
            'end_date', 'id', 'customer', 'abbreviation',
            'external_pm', 'external_sm',
        ]
        depth = 1


class GetProjectAllTeamSerilaizer(serializers.ModelSerializer):
    project_manager = userSerializerWithImage(required=True)
    scrum_master    = userSerializerWithImage(required=True)
    assigned_to     = userSerializerWithImage(many=True)
    progress        = serializers.SerializerMethodField()

    class Meta:
        model  = Project
        fields = ['name', 'project_manager', 'scrum_master', 'assigned_to', 'progress']

    def get_progress(self, obj):
        tasks           = Task.objects.filter(project=obj)
        completed_tasks = tasks.filter(status='Completed').count()
        total_tasks     = tasks.count()
        if total_tasks > 0:
            return round((completed_tasks / total_tasks) * 100)
        return 0


class GetAllProjectSerilaizer(serializers.ModelSerializer):
    assigned_to     = userSerializerWithImage(many=True)
    project_manager = userSerializerWithImage(required=True)
    scrum_master    = userSerializerWithImage(required=True)
    customer        = CustomerSerilaizer(required=True)

    class Meta:
        model  = Project
        fields = [
            'id', 'name', 'description', 'status', 'starter_at',
            'project_manager', 'scrum_master', 'customer',
            'assigned_to', 'end_date', 'abbreviation',
        ]


# ─── Update serializers ───────────────────────────────────────────────────────

class UpdateProjectSerilaizer(serializers.ModelSerializer):
    project_manager = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), required=False, allow_null=True
    )
    scrum_master = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), required=False, allow_null=True
    )
    customer = serializers.PrimaryKeyRelatedField(
        queryset=Customer.objects.all(), required=False
    )
    assigned_to = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), many=True, required=False
    )
    external_pm = serializers.EmailField(required=False, allow_null=True, allow_blank=True)
    external_sm = serializers.EmailField(required=False, allow_null=True, allow_blank=True)

    class Meta:
        model  = Project
        fields = (
            'id', 'name', 'description', 'status',
            'starter_at', 'end_date', 'abbreviation',
            'project_manager', 'scrum_master', 'customer', 'assigned_to',
            'external_pm', 'external_sm',
        )
        read_only_fields = ('id',)

    def update(self, instance, validated_data):
        assigned_to = validated_data.pop('assigned_to', None)

        instance.name         = validated_data.get('name',         instance.name)
        instance.description  = validated_data.get('description',  instance.description)
        instance.status       = validated_data.get('status',       instance.status)
        instance.abbreviation = validated_data.get('abbreviation', instance.abbreviation)

        if 'project_manager' in validated_data:
            instance.project_manager = validated_data.get('project_manager')
        if 'scrum_master' in validated_data:
            instance.scrum_master = validated_data.get('scrum_master')
        if 'customer' in validated_data:
            instance.customer = validated_data.get('customer')
        if 'external_pm' in validated_data:
            instance.external_pm = validated_data.get('external_pm') or None
        if 'external_sm' in validated_data:
            instance.external_sm = validated_data.get('external_sm') or None
        if validated_data.get('starter_at'):
            instance.starter_at = validated_data.get('starter_at')
        if validated_data.get('end_date'):
            instance.end_date = validated_data.get('end_date')

        instance.save()

        if assigned_to is not None:
            _sync_assigned_to(instance, assigned_to)

        return instance


class GetProjectByUserSerilaizer(serializers.ModelSerializer):
    project_manager = UserSerializer()
    scrum_master    = UserSerializer()
    assigned_to     = UserSerializer(many=True)
    progress        = serializers.SerializerMethodField()
    customer        = CustomerPhotoSerilaizer()

    class Meta:
        model  = Project
        fields = [
            'id', 'name', 'starter_at', 'description', 'status', 'end_date',
            'customer', 'project_manager', 'scrum_master', 'abbreviation',
            'assigned_to', 'progress',
        ]

    def get_progress(self, obj):
        tasks           = Task.objects.filter(project=obj)
        completed_tasks = tasks.filter(status='Completed').count()
        total_tasks     = tasks.count()
        if total_tasks > 0:
            return round((completed_tasks / total_tasks) * 100)
        return 0


class GetProjectBycreatorSerilaizer(serializers.ModelSerializer):
    class Meta:
        model  = Project
        fields = ['id', 'name', 'starter_at', 'description', 'status', 'end_date', 'abbreviation']


class GetProjectWithCustomerSerilaizer(serializers.ModelSerializer):
    customer = CustomerPhotoSerilaizer()

    class Meta:
        model  = Project
        fields = ['id', 'name', 'starter_at', 'description', 'status', 'end_date', 'abbreviation', 'customer']


class GetProjectBycreatorWithAffectedToSerilaizer(serializers.ModelSerializer):
    assigned_to = UserAssginedToProjectSerializer(many=True)

    class Meta:
        model  = Project
        fields = ['id', 'name', 'starter_at', 'description', 'status', 'end_date', 'customer', 'assigned_to', 'abbreviation']


class UpdateProjectManagerSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Project
        fields = ['project_manager']


class UpdateScrumMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Project
        fields = ['scrum_master']


class UpdateProjectTeamSerializer(serializers.Serializer):
    team_members = serializers.ListField(child=serializers.IntegerField(), required=False)

    def update(self, instance, validated_data):
        _sync_assigned_to(instance, validated_data.get('team_members', []))
        instance.save()
        return instance


class DashboardProjects(serializers.ModelSerializer):
    progress         = serializers.SerializerMethodField()
    completed_tasks  = serializers.SerializerMethodField()
    inprogress_tasks = serializers.SerializerMethodField()
    project_manager  = UserSerializer()

    class Meta:
        model  = Project
        fields = ['id', 'name', 'progress', 'completed_tasks', 'inprogress_tasks', 'project_manager']

    def get_progress(self, obj):
        tasks           = Task.objects.filter(project=obj)
        completed_tasks = tasks.filter(status='Completed').count()
        total_tasks     = tasks.count()
        if total_tasks > 0:
            return round((completed_tasks / total_tasks) * 100)
        return 0

    def get_completed_tasks(self, obj):
        return Task.objects.filter(project=obj, status='Completed').count()

    def get_inprogress_tasks(self, obj):
        return Task.objects.filter(project=obj, status='InProgress').count()