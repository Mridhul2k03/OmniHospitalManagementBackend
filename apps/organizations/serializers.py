"""Organization and subscription serializers."""
from typing import Any, Dict, Optional
from rest_framework import serializers
from .models import (
    Organization,
    OrganizationSubscription,
    SubscriptionBillingRecord,
    SubscriptionPlan,
)
from .services import SubscriptionEntitlementService


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPlan
        fields = [
            'id', 'code', 'name', 'description',
            'monthly_price', 'annual_price', 'currency',
            'enabled_modules', 'max_properties', 'max_users', 'max_rooms',
            'feature_flags', 'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ('id', 'created_at', 'updated_at')


class OrganizationSubscriptionSerializer(serializers.ModelSerializer):
    plan_code = serializers.CharField(source='plan.code', read_only=True)
    plan_name = serializers.CharField(source='plan.name', read_only=True)

    class Meta:
        model = OrganizationSubscription
        fields = [
            'id', 'organization', 'plan', 'plan_code', 'plan_name',
            'status', 'billing_cycle', 'contracted_monthly_amount',
            'trial_starts_at', 'trial_ends_at',
            'current_period_start', 'current_period_end', 'expires_at',
            'custom_max_properties', 'custom_max_users', 'custom_max_rooms',
            'custom_enabled_modules', 'custom_feature_flags',
            'upgraded_at', 'downgraded_at', 'suspended_at', 'cancelled_at',
            'created_at', 'updated_at',
        ]
        read_only_fields = ('id', 'created_at', 'updated_at')


class SubscriptionBillingRecordSerializer(serializers.ModelSerializer):
    organization_code = serializers.CharField(source='organization.code', read_only=True)

    class Meta:
        model = SubscriptionBillingRecord
        fields = [
            'id', 'organization', 'organization_code', 'subscription',
            'invoice_number', 'amount', 'currency', 'status',
            'period_start', 'period_end', 'paid_at', 'notes', 'created_at',
        ]
        read_only_fields = ('id', 'created_at')


class OrganizationSerializer(serializers.ModelSerializer):
    users_count = serializers.SerializerMethodField()
    properties_count = serializers.SerializerMethodField()
    subscription_status = serializers.SerializerMethodField()
    entitlements = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = [
            'id', 'name', 'code', 'legal_name', 'contact_email',
            'contact_phone', 'address', 'subscription_tier',
            'subscription_status', 'entitlements',
            'is_active', 'created_at', 'updated_at',
            'users_count', 'properties_count'
        ]
        read_only_fields = ('id', 'created_at', 'updated_at')

    def get_users_count(self, obj) -> int:
        if hasattr(obj, '_users_count'):
            return obj._users_count
        return obj.users.count() if hasattr(obj, 'users') else 0

    def get_properties_count(self, obj) -> int:
        if hasattr(obj, '_properties_count'):
            return obj._properties_count
        if hasattr(obj, 'properties_property_set'):
            return obj.properties_property_set.count()
        elif hasattr(obj, 'properties'):
            return obj.properties.count()
        return 0

    def get_subscription_status(self, obj) -> Optional[str]:
        return SubscriptionEntitlementService.get_effective_entitlements(obj).get('status')

    def get_entitlements(self, obj) -> Dict[str, Any]:
        ent = SubscriptionEntitlementService.get_effective_entitlements(obj)
        return {
            'tier': ent['tier'],
            'status': ent['status'],
            'is_accessible': ent['is_accessible'],
            'enabled_modules': ent['enabled_modules'],
            'max_properties': ent['max_properties'],
            'max_users': ent['max_users'],
            'max_rooms': ent['max_rooms'],
            'feature_flags': ent['feature_flags'],
        }
