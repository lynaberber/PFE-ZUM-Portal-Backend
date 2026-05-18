
from rest_framework import serializers
from urllib.parse import urlparse, unquote

from .models import ForecastProject, ForecastProjectFiles, ForecastProjectMember
from authentication.serializers import (
    UserAssginedToProjectSerializer,
    userSerializer,
    userSerializerWithImage,
    UserSerializer
)
from authentication.models import User
from customers.models import Customer
from customers.serializers import (
    CustomerPhotoSerilaizer,
    CustomerProjectSerilaizer,
    CustomerSerilaizer
)


# ─── helper ──────────────────────────────────────────────────────────────────

def _sync_assigned_to(project, users):
    incoming_ids = {u.pk if hasattr(u, 'pk') else int(u) for u in users}

    # add / keep
    for user in users:
        uid = user.pk if hasattr(user, 'pk') else int(user)
        ForecastProjectMember.objects.get_or_create(
            project=project,
            employee_id=uid,
        )

    # remove
    ForecastProjectMember.objects.filter(
        project=project
    ).exclude(employee_id__in=incoming_ids).delete()


# ─── File serializers  ────────────────────────────────────────────

class ForecastProjectFileSerializer(serializers.ModelSerializer):
    file_size = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()

    class Meta:
        model  = ForecastProjectFiles
        fields = ['id', 'file', 'forecast_project', 'file_size', 'file_name']

    def get_file_size(self, obj):
        if obj.file and hasattr(obj.file, 'size'):
            return obj.file.size
        return None

    def get_file_name(self, obj):
        if obj.file:
            url_path = urlparse(obj.file.url).path
            return unquote(url_path.split('/')[-1])
        return None


class FilesForecastProjectSerializer(serializers.ModelSerializer):
    file_size = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()

    class Meta:
        model  = ForecastProjectFiles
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


# ─── Custom field  ─────────────────────────────────────────────────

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

class ForecastProjectSerializer(serializers.ModelSerializer):
    files = ForecastProjectFileSerializer(many=True, read_only=True)
    uploaded_files = serializers.ListField(
        child=serializers.FileField(),
        allow_empty=True,
        required=False,
    )
    assigned_to = CustomPrimaryKeyRelatedField(
        queryset=User.objects.all(),
        many=True,
    )
    customer    = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())
    external_pm = serializers.EmailField(required=False, allow_null=True, allow_blank=True)
    external_sm = serializers.EmailField(required=False, allow_null=True, allow_blank=True)

    class Meta:
        model  = ForecastProject
        fields = '__all__'

    def create(self, validated_data):
        uploaded_files = validated_data.pop("uploaded_files", [])
        assigned_to    = validated_data.pop("assigned_to", [])

        forecast_project = ForecastProject.objects.create(**validated_data)

        for file in uploaded_files:
            ForecastProjectFiles.objects.create(
                forecast_project=forecast_project, file=file
            )

        _sync_assigned_to(forecast_project, assigned_to)

        return forecast_project


# ─── Read serializers────────────────────────────────────────

class GetForecastProjectsSerializer(serializers.ModelSerializer):
    project_manager = userSerializerWithImage(required=True)
    scrum_master    = userSerializerWithImage(required=True)
    assigned_to     = userSerializerWithImage(many=True)
    customer        = CustomerProjectSerilaizer(required=True)

    class Meta:
        model  = ForecastProject
        fields = [
            'name', 'description', 'status', 'starter_at',
            'project_manager', 'scrum_master', 'assigned_to',
            'end_date', 'id', 'customer', 'abbreviation',
            'converted_project', 'external_pm', 'external_sm',
        ]
        depth = 1


class GetForecastProjectSerializer(serializers.ModelSerializer):
    project_manager = userSerializerWithImage(required=True)
    scrum_master    = userSerializerWithImage(required=True)
    assigned_to     = userSerializerWithImage(many=True)
    customer        = CustomerProjectSerilaizer(required=True)

    class Meta:
        model  = ForecastProject
        fields = [
            'name', 'description', 'status', 'starter_at',
            'project_manager', 'scrum_master', 'assigned_to',
            'end_date', 'id', 'customer', 'abbreviation',
            'converted_project', 'created_at', 'external_pm', 'external_sm',
        ]
        depth = 1


class GetAllForecastProjectSerializer(serializers.ModelSerializer):
    assigned_to     = userSerializerWithImage(many=True)
    project_manager = userSerializerWithImage(required=True)
    scrum_master    = userSerializerWithImage(required=True)
    customer        = CustomerSerilaizer(required=True)

    class Meta:
        model  = ForecastProject
        fields = [
            'id', 'name', 'description', 'status', 'starter_at',
            'project_manager', 'scrum_master', 'customer',
            'assigned_to', 'end_date', 'abbreviation', 'converted_project',
        ]


# ─── Update serializers ───────────────────────────────────────────────────────

class UpdateForecastProjectSerializer(serializers.ModelSerializer):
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
        model  = ForecastProject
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


class UpdateForecastProjectManagerSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ForecastProject
        fields = ['project_manager']


class UpdateForecastScrumMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ForecastProject
        fields = ['scrum_master']


class UpdateForecastProjectTeamSerializer(serializers.Serializer):
    team_members = serializers.ListField(
        child=serializers.IntegerField(), required=True
    )

    def update(self, instance, validated_data):
        _sync_assigned_to(instance, validated_data.get('team_members', []))
        instance.save()
        return instance


class UpdateForecastProjectStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ForecastProject
        fields = ['status', 'converted_project']

    def validate(self, data):
        if data.get('status') == ForecastProject.STATUS_CONVERTED:
            if not data.get('converted_project') and not self.instance.converted_project:
                raise serializers.ValidationError(
                    "A converted_project must be specified when status is 'Converted'"
                )
        return data



class GetForecastProjectByUserSerializer(serializers.ModelSerializer):
    project_manager = UserSerializer()
    scrum_master    = UserSerializer()
    assigned_to     = UserSerializer(many=True)
    customer        = CustomerPhotoSerilaizer()

    class Meta:
        model  = ForecastProject
        fields = [
            'id', 'name', 'starter_at', 'description', 'status',
            'end_date', 'customer', 'project_manager', 'scrum_master',
            'abbreviation', 'assigned_to', 'converted_project',
        ]


class GetForecastProjectByCreatorSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ForecastProject
        fields = [
            'id', 'name', 'starter_at', 'description',
            'status', 'end_date', 'abbreviation', 'converted_project',
        ]


class GetForecastProjectWithCustomerSerializer(serializers.ModelSerializer):
    customer = CustomerPhotoSerilaizer()

    class Meta:
        model  = ForecastProject
        fields = [
            'id', 'name', 'starter_at', 'description', 'status',
            'end_date', 'abbreviation', 'customer', 'converted_project',
        ]


class GetForecastProjectByCreatorWithAssignedToSerializer(serializers.ModelSerializer):
    assigned_to = UserAssginedToProjectSerializer(many=True)

    class Meta:
        model  = ForecastProject
        fields = [
            'id', 'name', 'starter_at', 'description', 'status',
            'end_date', 'customer', 'assigned_to', 'abbreviation', 'converted_project',
        ]


class GetForecastProjectAllTeamSerializer(serializers.ModelSerializer):
    project_manager = userSerializerWithImage(required=True)
    scrum_master    = userSerializerWithImage(required=True)
    assigned_to     = userSerializerWithImage(many=True)

    class Meta:
        model  = ForecastProject
        fields = ['name', 'project_manager', 'scrum_master', 'assigned_to', 'status']


class DashboardForecastProjects(serializers.ModelSerializer):
    project_manager = UserSerializer()
    is_converted    = serializers.SerializerMethodField()

    class Meta:
        model  = ForecastProject
        fields = [
            'id', 'name', 'status', 'is_converted',
            'project_manager', 'starter_at', 'end_date',
        ]

    def get_is_converted(self, obj):
        return obj.status == ForecastProject.STATUS_CONVERTED and obj.converted_project is not None


class ConvertForecastToProjectSerializer(serializers.Serializer):
    forecast_project_id = serializers.IntegerField()

    def validate_forecast_project_id(self, value):
        try:
            forecast = ForecastProject.objects.get(id=value)
            if forecast.status == ForecastProject.STATUS_CONVERTED:
                raise serializers.ValidationError(
                    "This forecast project has already been converted"
                )
            return value
        except ForecastProject.DoesNotExist:
            raise serializers.ValidationError("Forecast project does not exist")