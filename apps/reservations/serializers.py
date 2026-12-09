"""Reservation serializers."""
from rest_framework import serializers
from .models import Reservation, ReservationRoom


class ReservationRoomSerializer(serializers.ModelSerializer):
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    room_number = serializers.CharField(source='allocated_room.room_number', read_only=True)

    class Meta:
        model = ReservationRoom
        fields = '__all__'


class ReservationSerializer(serializers.ModelSerializer):
    reservation_rooms = ReservationRoomSerializer(many=True, read_only=True)
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    property_name = serializers.CharField(source='property.name', read_only=True)
    total_nights = serializers.IntegerField(read_only=True)

    class Meta:
        model = Reservation
        fields = '__all__'
        read_only_fields = ('id', 'confirmation_code', 'total_amount', 'created_at', 'updated_at')


class CreateReservationRequestSerializer(serializers.Serializer):
    property_id = serializers.UUIDField(required=False)
    propertyId = serializers.UUIDField(required=False)
    guest = serializers.DictField(required=False)
    guest_id = serializers.UUIDField(required=False)
    guestId = serializers.UUIDField(required=False)
    guest_first_name = serializers.CharField(required=False, allow_blank=True)
    guest_last_name = serializers.CharField(required=False, allow_blank=True)
    guest_email = serializers.EmailField(required=False, allow_blank=True)
    guest_phone = serializers.CharField(required=False, allow_blank=True)
    room_type_id = serializers.UUIDField(required=False)
    roomTypeId = serializers.UUIDField(required=False)
    room_id = serializers.UUIDField(required=False)
    roomId = serializers.UUIDField(required=False)
    check_in_date = serializers.DateField(required=False)
    checkInDate = serializers.DateField(required=False)
    check_out_date = serializers.DateField(required=False)
    checkOutDate = serializers.DateField(required=False)
    total_adults = serializers.IntegerField(default=1, min_value=1, required=False)
    totalAdults = serializers.IntegerField(default=1, min_value=1, required=False)
    total_children = serializers.IntegerField(default=0, min_value=0, required=False)
    totalChildren = serializers.IntegerField(default=0, min_value=0, required=False)
    source = serializers.CharField(default='DIRECT', required=False)
    channel = serializers.CharField(required=False)
    special_requests = serializers.CharField(required=False, allow_blank=True)
    specialRequests = serializers.CharField(required=False, allow_blank=True)
    idempotency_key = serializers.CharField(required=False, allow_blank=True)
    room_count = serializers.IntegerField(default=1, min_value=1, max_value=50, required=False)
    quantity = serializers.IntegerField(min_value=1, max_value=50, required=False)


class ModifyReservationRequestSerializer(serializers.Serializer):
    check_in_date = serializers.DateField(required=False)
    check_out_date = serializers.DateField(required=False)
    room_type_id = serializers.UUIDField(required=False)
    total_adults = serializers.IntegerField(min_value=1, required=False)
    total_children = serializers.IntegerField(min_value=0, required=False)
    special_requests = serializers.CharField(required=False, allow_blank=True)
