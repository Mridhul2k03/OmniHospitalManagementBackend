"""Room, RoomType, Amenity, RatePlan, and RoomRate serializers."""
from rest_framework import serializers
from apps.properties.models import Property
from .models import RoomAmenity, RoomType, Room, RatePlan, RoomRate


class RoomAmenitySerializer(serializers.ModelSerializer):
    class Meta:
        model = RoomAmenity
        fields = '__all__'


class RoomTypeSerializer(serializers.ModelSerializer):
    amenities = RoomAmenitySerializer(many=True, read_only=True)
    property = serializers.PrimaryKeyRelatedField(queryset=Property.objects.all(), required=False, allow_null=True)
    code = serializers.SlugField(required=False)
    property_name = serializers.CharField(source='property.name', read_only=True)

    class Meta:
        model = RoomType
        fields = '__all__'
        validators = []


class RoomSerializer(serializers.ModelSerializer):
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    base_price = serializers.DecimalField(source='room_type.base_price', max_digits=10, decimal_places=2, read_only=True)
    floor_name = serializers.CharField(source='floor.name', read_only=True)
    floor_number = serializers.IntegerField(source='floor.floor_number', read_only=True, default=1)
    property = serializers.PrimaryKeyRelatedField(queryset=Property.objects.all(), required=False)
    room_type = serializers.PrimaryKeyRelatedField(queryset=RoomType.objects.all(), required=False)

    class Meta:
        model = Room
        fields = '__all__'


class RatePlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = RatePlan
        fields = '__all__'


class RoomRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = RoomRate
        fields = '__all__'
