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

    def validate(self, attrs):
        base_price = attrs.get('base_price', getattr(self.instance, 'base_price', None))
        if base_price is not None and base_price < 0:
            raise serializers.ValidationError({'base_price': 'Base price cannot be negative.'})

        base_occ = attrs.get('base_occupancy', getattr(self.instance, 'base_occupancy', 2))
        max_occ = attrs.get('max_occupancy', getattr(self.instance, 'max_occupancy', 4))
        if base_occ is not None and max_occ is not None and max_occ < base_occ:
            raise serializers.ValidationError({'max_occupancy': 'Maximum occupancy must be >= base occupancy.'})

        return attrs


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
