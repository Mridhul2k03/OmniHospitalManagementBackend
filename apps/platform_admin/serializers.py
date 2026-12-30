"""
Serializers for the Cross-Tenant Platform SuperAdmin Control Center.
Implements automated bootstrapping, subscription entitlements, billing records, and audit serialization.
"""
import uuid
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.text import slugify
from typing import Any, Dict, Optional
from rest_framework import serializers
from apps.organizations.models import (
    Organization,
    OrganizationSubscription,
    SubscriptionBillingRecord,
    SubscriptionPlan,
)
from apps.organizations.serializers import (
    OrganizationSubscriptionSerializer,
    SubscriptionBillingRecordSerializer,
    SubscriptionPlanSerializer,
)
from apps.organizations.services import SubscriptionEntitlementService, SubscriptionService
from apps.accounts.models import User
from apps.properties.models import Property
from common.auditing import emit_audit_event
from .models import PlatformAuditLog


class PlatformTenantSerializer(serializers.ModelSerializer):
    users_count = serializers.SerializerMethodField()
    properties_count = serializers.SerializerMethodField()
    subscription_tier = serializers.CharField()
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
            'monthly_price': str(ent['monthly_price']),
            'currency': ent['currency'],
        }


class PlatformTenantCreateSerializer(serializers.ModelSerializer):
    code = serializers.CharField(required=False, allow_blank=True)
    property_name = serializers.CharField(required=False, allow_blank=True)
    property_code = serializers.CharField(required=False, allow_blank=True)
    property_city = serializers.CharField(required=False, allow_blank=True)
    property_state = serializers.CharField(required=False, allow_blank=True)
    property_country = serializers.CharField(required=False, allow_blank=True)
    property_currency = serializers.CharField(required=False, allow_blank=True)
    admin_name = serializers.CharField(required=False, allow_blank=True)
    admin_phone = serializers.CharField(required=False, allow_blank=True)
    admin_email = serializers.EmailField(required=False, allow_blank=True)
    admin_password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    admin_first_name = serializers.CharField(required=False, allow_blank=True)
    admin_last_name = serializers.CharField(required=False, allow_blank=True)
    admin_username = serializers.CharField(required=False, allow_blank=True)
    trial_days = serializers.IntegerField(required=False, min_value=1, max_value=365)
    billing_cycle = serializers.ChoiceField(choices=['MONTHLY', 'ANNUAL', 'CUSTOM'], required=False)
    contracted_monthly_amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)

    class Meta:
        model = Organization
        fields = [
            'id', 'name', 'code', 'legal_name', 'contact_email',
            'contact_phone', 'address', 'subscription_tier',
            'property_name', 'property_code', 'property_city', 'property_state',
            'property_country', 'property_currency',
            'admin_name', 'admin_phone', 'admin_email', 'admin_password',
            'admin_first_name', 'admin_last_name', 'admin_username',
            'trial_days', 'billing_cycle', 'contracted_monthly_amount',
        ]
        read_only_fields = ('id',)

    def validate(self, attrs):
        if not attrs.get('code') and attrs.get('name'):
            base_slug = slugify(attrs['name'])
            candidate = base_slug
            idx = 1
            while Organization.objects.filter(code=candidate).exists():
                candidate = f"{base_slug}-{idx}"
                idx += 1
            attrs['code'] = candidate
        admin_password = attrs.get('admin_password')
        if admin_password:
            try:
                validate_password(admin_password)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({'admin_password': list(exc.messages)})
        return attrs

    def create(self, validated_data):
        admin_email = validated_data.pop('admin_email', None)
        admin_password = validated_data.pop('admin_password', None)
        admin_name = validated_data.pop('admin_name', '')
        admin_phone = validated_data.pop('admin_phone', '')
        admin_first_name = validated_data.pop('admin_first_name', '')
        admin_last_name = validated_data.pop('admin_last_name', '')
        admin_username = validated_data.pop('admin_username', None)

        if admin_name and not admin_first_name:
            parts = admin_name.strip().split(' ', 1)
            admin_first_name = parts[0]
            admin_last_name = parts[1] if len(parts) > 1 else ''

        prop_name = validated_data.pop('property_name', None)
        prop_code = validated_data.pop('property_code', None)
        prop_city = validated_data.pop('property_city', '') or 'New York'
        prop_state = validated_data.pop('property_state', '') or 'NY'
        prop_country = validated_data.pop('property_country', '') or 'United States'
        prop_currency = validated_data.pop('property_currency', '') or 'USD'

        trial_days = validated_data.pop('trial_days', None)
        billing_cycle = validated_data.pop('billing_cycle', None)
        contracted_monthly_amount = validated_data.pop('contracted_monthly_amount', None)

        tier = (validated_data.get('subscription_tier') or 'ENTERPRISE').upper()
        validated_data['subscription_tier'] = tier

        request = self.context.get('request')
        actor = getattr(request, 'user', None)

        with transaction.atomic():
            # 1. Provision Tenant Organization Record
            organization = Organization.objects.create(**validated_data)

            # 2. Initialize Subscription record bound to configured plan
            sub = SubscriptionService.ensure_subscription(organization, trial_days=trial_days)
            updates = []
            if billing_cycle:
                sub.billing_cycle = billing_cycle
                updates.append('billing_cycle')
            if contracted_monthly_amount is not None:
                sub.contracted_monthly_amount = contracted_monthly_amount
                updates.append('contracted_monthly_amount')
            if updates:
                sub.save(update_fields=updates + ['updated_at'])

            # 3. Auto-bootstrap initial primary property scope
            effective_prop_code = prop_code or f"{organization.code.upper()[:4]}-01"
            effective_prop_name = prop_name or f"{organization.name} Primary Property"

            Property.objects.get_or_create(
                organization=organization,
                code=effective_prop_code,
                defaults={
                    'name': effective_prop_name,
                    'property_type': 'HOTEL',
                    'contact_email': organization.contact_email,
                    'contact_phone': organization.contact_phone or '+1 (555) 010-0000',
                    'address': organization.address or '742 Main Street',
                    'city': prop_city,
                    'state': prop_state,
                    'country': prop_country,
                    'postal_code': '10001',
                    'currency': prop_currency,
                    'check_in_time': '15:00',
                    'check_out_time': '11:00',
                }
            )

            # 4. Auto-bootstrap initial Organization Administrator if credentials provided
            if admin_email and admin_password:
                if not User.objects.filter(email=admin_email).exists():
                    fallback_username = admin_email.split('@')[0]
                    if User.objects.filter(username=fallback_username).exists():
                        fallback_username = f"{fallback_username}_{organization.code.replace('-', '_')}"
                    username_to_use = admin_username or fallback_username
                    if User.objects.filter(username=username_to_use).exists():
                        username_to_use = f"{username_to_use}_{uuid.uuid4().hex[:6]}"

                    User.objects.create_user(
                        email=admin_email,
                        username=username_to_use,
                        password=admin_password,
                        first_name=admin_first_name,
                        last_name=admin_last_name,
                        phone_number=admin_phone,
                        organization=organization,
                        role='ORG_ADMIN',
                        is_staff=True
                    )

        emit_audit_event(
            action='TENANT_PROVISIONED',
            actor=actor,
            organization=organization,
            resource_type='Organization',
            resource_id=str(organization.id),
            metadata={'tier': tier, 'trial_days': trial_days},
        )
        return organization


class PlatformUserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    organization_name = serializers.CharField(source='organization.name', read_only=True)
    organization_code = serializers.CharField(source='organization.code', read_only=True)

    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'first_name', 'last_name',
            'full_name', 'role', 'organization', 'organization_name',
            'organization_code', 'phone_number', 'is_active',
            'is_staff', 'is_superuser', 'is_2fa_enabled', 'date_joined'
        ]
        read_only_fields = ('id', 'date_joined')


class PlatformAuditLogSerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(source='organization.id', read_only=True)
    description = serializers.SerializerMethodField()

    class Meta:
        model = PlatformAuditLog
        fields = [
            'id', 'request_id', 'organization_id', 'actor_email',
            'action', 'resource_type', 'resource_id',
            'ip_address', 'metadata', 'description', 'timestamp',
        ]

    def get_description(self, obj):
        return f"{obj.action} on {obj.resource_type} ({obj.resource_id})"


class PlatformSuperAdminLoginSerializer(serializers.Serializer):
    """Dedicated login serializer for ILA Platform SuperAdmins (no tenant organization required)."""
    email = serializers.EmailField(required=True)
    password = serializers.CharField(write_only=True, required=True, trim_whitespace=False)
