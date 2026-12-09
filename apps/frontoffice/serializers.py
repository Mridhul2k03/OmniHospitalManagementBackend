"""Front office serializers."""
from rest_framework import serializers
from .models import StayLog


class StayLogSerializer(serializers.ModelSerializer):
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    room_number = serializers.CharField(source='room.room_number', read_only=True)
    confirmation_code = serializers.CharField(source='reservation.confirmation_code', read_only=True)

    class Meta:
        model = StayLog
        fields = '__all__'
        read_only_fields = ('id', 'check_in_time', 'check_out_time', 'created_at', 'updated_at')


class CheckInRequestSerializer(serializers.Serializer):
    reservation_id = serializers.UUIDField()
    room_id = serializers.UUIDField()
    is_id_verified = serializers.BooleanField(default=True)
    signature_url = serializers.URLField(required=False, allow_blank=True)
    key_cards_issued = serializers.IntegerField(default=1, min_value=1)


class CheckOutRequestSerializer(serializers.Serializer):
    reservation_id = serializers.UUIDField()


class RoomTransferRequestSerializer(serializers.Serializer):
    reservation_id = serializers.UUIDField()
    new_room_id = serializers.UUIDField()
