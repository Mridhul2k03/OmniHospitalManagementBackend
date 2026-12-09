"""Corporate governance and shareholder portal serializers with cross-tenant FK validation."""
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from common.tenancy.access import resolve_effective_organization
from .models import (
    DividendDistribution,
    ExecutiveAssignment,
    FinancialReport,
    PropertyGroup,
    Region,
    ShareholderProfile,
)


class RegionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Region
        fields = '__all__'
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')


class PropertyGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = PropertyGroup
        fields = '__all__'
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')

    def validate_region(self, value):
        req = self.context.get('request')
        org = resolve_effective_organization(req.user) if req else None
        if org and value.organization_id != org.id:
            raise ValidationError("Region must belong to the active organization.")
        return value


class ExecutiveAssignmentSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.full_name', read_only=True)

    class Meta:
        model = ExecutiveAssignment
        fields = '__all__'
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')

    def validate_user(self, value):
        req = self.context.get('request')
        org = resolve_effective_organization(req.user) if req else None
        if org and value.organization_id != org.id:
            raise ValidationError("Executive user must belong to the active organization.")
        return value

    def validate_assigned_regions(self, value):
        req = self.context.get('request')
        org = resolve_effective_organization(req.user) if req else None
        if org:
            for reg in value:
                if reg.organization_id != org.id:
                    raise ValidationError(f"Region '{reg.name}' belongs to a different organization.")
        return value


class ShareholderProfileSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.full_name', read_only=True)
    user_email = serializers.CharField(source='user.email', read_only=True)

    class Meta:
        model = ShareholderProfile
        fields = '__all__'
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')

    def validate_user(self, value):
        req = self.context.get('request')
        org = resolve_effective_organization(req.user) if req else None
        if org and value.organization_id != org.id:
            raise ValidationError("Shareholder user must belong to the active organization.")
        return value

    def validate_authorized_properties(self, value):
        req = self.context.get('request')
        org = resolve_effective_organization(req.user) if req else None
        if org:
            for prop in value:
                if prop.organization_id != org.id:
                    raise ValidationError(f"Property '{prop.name}' belongs to a different organization.")
        return value


class DividendDistributionSerializer(serializers.ModelSerializer):
    shareholder_name = serializers.CharField(source='shareholder.user.full_name', read_only=True)

    class Meta:
        model = DividendDistribution
        fields = '__all__'
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')

    def validate_shareholder(self, value):
        req = self.context.get('request')
        org = resolve_effective_organization(req.user) if req else None
        if org and value.organization_id != org.id:
            raise ValidationError("Shareholder profile must belong to the active organization.")
        return value


class FinancialReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinancialReport
        fields = '__all__'
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')
