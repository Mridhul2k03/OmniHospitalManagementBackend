"""Dynamic pricing serializer backed by real room occupancy data and rule validation."""
from rest_framework import serializers

from apps.rooms.models import RoomType
from common.tenancy.access import resolve_effective_organization, validate_tenant_and_property_access
from .models import DynamicPricingRule
from .services import DynamicPricingService


class DynamicPricingRuleSerializer(serializers.ModelSerializer):
    roomType = serializers.PrimaryKeyRelatedField(
        source='room_type',
        queryset=RoomType.objects.select_related('property').all(),
        required=False,
    )
    roomTypeId = serializers.CharField(source='room_type.id', read_only=True)
    roomTypeName = serializers.CharField(source='room_type.name', read_only=True)
    baseRate = serializers.DecimalField(source='room_type.base_price', max_digits=10, decimal_places=2, read_only=True)
    calculatedRate = serializers.SerializerMethodField()
    demandBand = serializers.CharField(source='demand_band', required=False)
    surgeMultiplier = serializers.DecimalField(source='surge_multiplier', max_digits=4, decimal_places=2, required=False)
    priority = serializers.IntegerField(required=False, min_value=1)
    isActive = serializers.BooleanField(source='is_active', required=False)
    effectiveFrom = serializers.DateField(source='effective_from', required=False, allow_null=True)
    effectiveTo = serializers.DateField(source='effective_to', required=False, allow_null=True)
    minRate = serializers.DecimalField(source='min_rate', max_digits=10, decimal_places=2, required=False, allow_null=True)
    maxRate = serializers.DecimalField(source='max_rate', max_digits=10, decimal_places=2, required=False, allow_null=True)
    occupancyPace = serializers.SerializerMethodField()
    isManualOverride = serializers.BooleanField(source='is_manual_override', required=False)
    manualOverrideRate = serializers.DecimalField(
        source='manual_override_rate', max_digits=10, decimal_places=2, allow_null=True, required=False
    )
    overrideReason = serializers.CharField(source='override_reason', required=False, allow_blank=True)

    class Meta:
        model = DynamicPricingRule
        fields = [
            'id', 'roomType', 'roomTypeId', 'roomTypeName', 'baseRate', 'calculatedRate',
            'demandBand', 'surgeMultiplier', 'priority', 'isActive',
            'effectiveFrom', 'effectiveTo', 'minRate', 'maxRate',
            'occupancyPace', 'isManualOverride', 'manualOverrideRate', 'overrideReason',
        ]

    def get_calculatedRate(self, obj) -> float:
        return obj.calculated_rate

    def get_occupancyPace(self, obj) -> str:
        occ = DynamicPricingService.compute_room_type_occupancy(obj.room_type)
        if occ['total_rooms'] == 0:
            return "0% Booked (No rooms configured)"
        return f"{occ['occupancy_pct']:.0f}% Booked ({occ['occupied_rooms']}/{occ['total_rooms']} rooms)"

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        org = resolve_effective_organization(user) if user else getattr(self.instance, 'organization', None)
        room_type = attrs.get('room_type') or getattr(self.instance, 'room_type', None)
        if not room_type:
            raise serializers.ValidationError({'roomType': 'roomType is required.'})
        if user and getattr(user, 'is_authenticated', False):
            validate_tenant_and_property_access(user, room_type, label='RoomType')
        if org:
            DynamicPricingService.validate_rule_attributes(org, attrs, instance=self.instance)
        return attrs
