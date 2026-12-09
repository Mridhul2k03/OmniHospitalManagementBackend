"""Property, Building, and Floor serializers."""
from rest_framework import serializers
from .models import Property, Building, Floor


class FloorSerializer(serializers.ModelSerializer):
    building = serializers.PrimaryKeyRelatedField(queryset=Building.objects.all(), required=False, allow_null=True)
    building_name = serializers.CharField(source='building.name', read_only=True)
    property_id = serializers.UUIDField(source='building.property.id', read_only=True)
    property_name = serializers.CharField(source='building.property.name', read_only=True)

    class Meta:
        model = Floor
        fields = '__all__'
        read_only_fields = ('id',)
        validators = []


class BuildingSerializer(serializers.ModelSerializer):
    property = serializers.PrimaryKeyRelatedField(queryset=Property.objects.all(), required=False, allow_null=True)
    property_name = serializers.CharField(source='property.name', read_only=True)
    code = serializers.SlugField(required=False)
    floors = FloorSerializer(many=True, read_only=True)

    class Meta:
        model = Building
        fields = '__all__'
        read_only_fields = ('id',)
        validators = []


class PropertySerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source='organization.name', read_only=True)
    buildings = BuildingSerializer(many=True, read_only=True)

    class Meta:
        model = Property
        fields = '__all__'
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')
