from authentication.serializers import UserSerializer, userSerializerWithImage
from .models import TT, WorkRemoteSettings
from rest_framework import serializers


class TTSerialzer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = TT
        fields = ['id', 'sequence_number', 'user', 'tt_start', 'tt_end', 'number_of_days', 'status', 'remote_type', 'day_type', 'reason', 'notes', 'created_at', 'submitted_at', 'rejected_at', 'reopened_at', 'canceled_at', 'closed_at', 'manager_comment', 'dates_details']


class TTAdminSerialzer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    available_balance = serializers.SerializerMethodField()

    class Meta:
        model = TT
        fields = ['id', 'sequence_number', 'user', 'tt_start', 'tt_end', 'number_of_days', 'status', 'remote_type', 'day_type', 'reason', 'notes', 'created_at', 'submitted_at', 'rejected_at', 'reopened_at', 'canceled_at', 'closed_at', 'manager_comment', 'dates_details', 'available_balance']

    def get_available_balance(self, obj):
        from .models import get_available_balance
        return get_available_balance(obj.user, target_date=obj.tt_start)


class CreateTTSerialzer(serializers.ModelSerializer):
    class Meta:
        model = TT
        fields = ['user', 'sequence_number', 'tt_start', 'tt_end', 'number_of_days', 'status', 'remote_type', 'day_type', 'reason', 'notes', 'created_at', 'submitted_at', 'rejected_at', 'reopened_at', 'canceled_at', 'closed_at', 'manager_comment', 'dates_details']
class WorkRemoteSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkRemoteSettings
        fields = '__all__'
