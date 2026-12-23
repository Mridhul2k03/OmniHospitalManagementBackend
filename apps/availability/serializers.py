"""
Availability search serializers.
"""
from rest_framework import serializers


class AvailableRoomTypeSerializer(serializers.Serializer):
    room_type_id = serializers.UUIDField()
    name = serializers.CharField()
    code = serializers.CharField()
    base_occupancy = serializers.IntegerField()
    max_occupancy = serializers.IntegerField()
    nightly_rate = serializers.FloatField()
    total_nights = serializers.IntegerField()
    estimated_total = serializers.FloatField()


class AvailableRoomSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    room_id = serializers.UUIDField()
    room_number = serializers.CharField()
    room_type_id = serializers.UUIDField()
    room_type_name = serializers.CharField()
    floor_id = serializers.UUIDField(allow_null=True)
    floor_name = serializers.CharField(allow_null=True)
    floor_number = serializers.IntegerField(allow_null=True)
    status = serializers.CharField()
    nightly_rate = serializers.FloatField()
    total_nights = serializers.IntegerField()
    estimated_total = serializers.FloatField()
    created_at = serializers.DateTimeField(allow_null=True)
    is_default = serializers.BooleanField(default=False)


class AvailabilitySearchResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    property_id = serializers.UUIDField()
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    total_nights = serializers.IntegerField()
    available_room_types = AvailableRoomTypeSerializer(many=True)
    available_rooms = AvailableRoomSerializer(many=True)
    default_room_id = serializers.UUIDField(allow_null=True)
    default_room = AvailableRoomSerializer(allow_null=True)
