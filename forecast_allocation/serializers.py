from rest_framework import serializers
from .models import ForecastAllocation, calculate_working_days
from .models import ForecastProject , ForecastProjectMember
from authentication.models import User
from authentication.serializers import userSerializerWithImage
from datetime import datetime

class ForecastProjectShortSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ForecastProject 
        fields = ['id', 'name', 'abbreviation', 'status', 'starter_at', 'end_date']


# ─── CREATE / UPDATE ──────────────────────────────────────────────────────────

class ForecastAllocationSerializer(serializers.ModelSerializer):
    forecast_project_member = serializers.PrimaryKeyRelatedField(
        queryset=ForecastProjectMember.objects.select_related('employee', 'project')
    )
    position = serializers.CharField(required=False, allow_blank=True, write_only=True)
    normal_hours = serializers.DecimalField(max_digits=7, decimal_places=2, read_only=True)
    forecast_allocation_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)

    class Meta:
        model  = ForecastAllocation
        fields = [
            'id', 'forecast_project_member', 'position',
            'forecast_start_date', 'forecast_end_date',
            'normal_hours', 'forecast_billable_hours',
            'forecast_allocation_percentage', 'created_at',
        ]
        read_only_fields = ['id', 'normal_hours', 'forecast_allocation_percentage', 'created_at']

    def validate(self, attrs):
            start  = attrs.get('forecast_start_date')
            end    = attrs.get('forecast_end_date')
            member = attrs.get('forecast_project_member')

            if start and end:
                if end < start:
                    raise serializers.ValidationError(
                        {'forecast_end_date': 'End date must be on or after start date.'})
                if calculate_working_days(start, end) == 0:
                    raise serializers.ValidationError(
                        {'forecast_start_date': 'The selected date range contains no working days (Mon–Fri).'})

            if member and start and end:
                project = member.project

                if project.starter_at and start < project.starter_at.date():
                    raise serializers.ValidationError({
                        'forecast_start_date':
                            f'Start date cannot be before the project start date '
                            f'({project.starter_at.date()}).'
                    })

                if project.end_date and end > project.end_date:
                    raise serializers.ValidationError({
                        'forecast_end_date':
                            f'End date cannot be after the project end date '
                            f'({project.end_date}).'
                    })
            if member and member.project.status != ForecastProject.STATUS_PROSPECT:
                raise serializers.ValidationError(
                    {'forecast_project_member': 'Only Prospect projects can be allocated.'})

            if member:
                existing_qs = ForecastAllocation.objects.filter(
                    forecast_project_member=member
                )
                instance = self.instance
                if instance:
                    existing_qs = existing_qs.exclude(pk=instance.pk)
                if existing_qs.exists():
                    raise serializers.ValidationError({
                        'forecast_project_member':
                            f'{member.employee.firstname} {member.employee.lastname} '
                            f'is already allocated to {member.project.name}. '
                            f'Edit the existing allocation instead.'
                    })
            return attrs
    def _save_position(self, member, position):
        if position is not None:
            member.position = position
            member.save(update_fields=['position'])

    def create(self, validated_data):
        position = validated_data.pop('position', None)
        instance = ForecastAllocation(**validated_data)
        instance.save()
        self._save_position(instance.forecast_project_member, position)
        return instance

    def update(self, instance, validated_data):
        position = validated_data.pop('position', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        instance.refresh_from_db()
        self._save_position(instance.forecast_project_member, position)
        return instance
        
# ─── READ ─────────────────────────────────────────────────────────────────────

class GetForecastAllocationSerializer(serializers.ModelSerializer):
    employee = userSerializerWithImage(source='forecast_project_member.employee', read_only=True)
    project  = ForecastProjectShortSerializer(source='forecast_project_member.project',read_only=True)
    position = serializers.CharField(source='forecast_project_member.position', read_only=True)
    class Meta:
        model  = ForecastAllocation
        fields = [
            'id', 'employee', 'project',
            'position',
            'forecast_start_date', 'forecast_end_date',
            'normal_hours', 'forecast_billable_hours',
            'forecast_allocation_percentage', 'created_at',
        ]


class GetForecastAllocationByProjectSerializer(serializers.ModelSerializer):
    employee = userSerializerWithImage(
        source='forecast_project_member.employee',
        read_only=True
    )

    position = serializers.CharField(
        source='forecast_project_member.position',
        read_only=True
    )

    class Meta:
        model = ForecastAllocation
        fields = [
            'id',
            'employee',
            'position',
            'forecast_start_date',
            'forecast_end_date',
            'normal_hours',
            'forecast_billable_hours',
            'forecast_allocation_percentage',
        ]

class GetForecastAllocationByEmployeeSerializer(serializers.ModelSerializer):
    project = ForecastProjectShortSerializer(
        source='forecast_project_member.project',
        read_only=True
    )

    position = serializers.CharField(
        source='forecast_project_member.position',
        read_only=True
    )

    class Meta:
        model = ForecastAllocation
        fields = [
            'id',
            'project',
            'position',
            'forecast_start_date',
            'forecast_end_date',
            'normal_hours',
            'forecast_billable_hours',
            'forecast_allocation_percentage',
        ]

# ─── Insights ─────────────────────────────────────────────────────────────────

class AllocationComparisonSerializer(serializers.Serializer):
    month                       = serializers.CharField()
    forecast_allocation_percent = serializers.FloatField()
    actual_allocation_percent   = serializers.FloatField()
    variance_percent            = serializers.FloatField()
    status                      = serializers.CharField()
    color                       = serializers.CharField()
    suggested_action            = serializers.CharField()
    