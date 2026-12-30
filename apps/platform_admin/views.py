"""
Views for the Cross-Tenant Platform SuperAdmin Control Center.
Provides real metrics from configured subscriptions/financial records,
tenant provisioning, subscription plan/entitlement management, platform users,
persisted audit logs, and real infrastructure health probes.
"""
import uuid
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count
from django.utils import timezone
from rest_framework import permissions, viewsets, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action

from apps.accounts.models import User
from apps.accounts.serializers import CustomTokenObtainPairSerializer
from apps.accounts.services import revoke_user_tokens
from apps.accounts.views import _set_auth_cookies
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
from apps.properties.models import Property
from apps.rooms.models import Room
from apps.reservations.models import Reservation
from common.auditing import emit_audit_event
from .models import PlatformAuditLog
from .permissions import IsPlatformSuperAdmin
from .serializers import (
    PlatformSuperAdminLoginSerializer,
    PlatformTenantSerializer,
    PlatformTenantCreateSerializer,
    PlatformUserSerializer,
    PlatformAuditLogSerializer,
)


def _check_database_health() -> bool:
    from django.db import connection
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    except Exception:
        return False


def _check_cache_health() -> bool:
    probe_key = f"hmos:health:{uuid.uuid4().hex}"
    try:
        cache.set(probe_key, "ok", timeout=10)
        val = cache.get(probe_key)
        cache.delete(probe_key)
        return val == "ok"
    except Exception:
        return False


class PlatformSuperAdminLoginView(APIView):
    """
    Dedicated login endpoint for ILA Platform SuperAdmins (/api/v1/platform/auth/login/).
    Works without a tenant organization (organization=None) while strictly rejecting
    non-superuser accounts (403 Forbidden). Does not alter hotel tenant /api/v1/auth/login/.
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'auth_login'
    serializer_class = PlatformSuperAdminLoginSerializer

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email'].strip().lower()
        password = serializer.validated_data['password']

        user = authenticate(request, username=email, password=password)
        if not user:
            return Response(
                {'success': False, 'error': {'code': 'INVALID_CREDENTIALS', 'message': 'Invalid email or password.'}},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if not user.is_active:
            return Response(
                {'success': False, 'error': {'code': 'ACCOUNT_INACTIVE', 'message': 'Account is inactive.'}},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not user.is_superuser:
            return Response(
                {'success': False, 'error': {'code': 'FORBIDDEN', 'message': 'Forbidden: Access restricted strictly to ILA SaaS Platform SuperAdmins.'}},
                status=status.HTTP_403_FORBIDDEN,
            )

        refresh = CustomTokenObtainPairSerializer.get_token(user)
        access_token = str(refresh.access_token)
        refresh_token = str(refresh)

        emit_audit_event(
            action='PLATFORM_SUPERADMIN_LOGIN',
            actor=user,
            organization=user.organization,
            resource_type='User',
            resource_id=str(user.id),
        )

        response = Response({
            'success': True,
            'access': access_token,
            'refresh': refresh_token,
            'is_platform_admin': True,
            'user': {
                'id': str(user.id),
                'email': user.email,
                'username': user.username,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'full_name': user.full_name,
                'role': user.role,
                'organization_id': str(user.organization_id) if user.organization_id else None,
                'is_superuser': user.is_superuser,
                'is_staff': user.is_staff,
            },
        }, status=status.HTTP_200_OK)
        _set_auth_cookies(response, access_token=access_token, refresh_token=refresh_token)
        return response


class PlatformSuperAdminMeView(APIView):
    """Returns the authenticated Platform SuperAdmin profile without requiring an organization."""
    permission_classes = [IsPlatformSuperAdmin]

    def get(self, request):
        user = request.user
        return Response({
            'success': True,
            'is_platform_admin': True,
            'user': {
                'id': str(user.id),
                'email': user.email,
                'username': user.username,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'full_name': user.full_name,
                'role': user.role,
                'organization_id': str(user.organization_id) if user.organization_id else None,
                'is_superuser': user.is_superuser,
                'is_staff': user.is_staff,
            },
        }, status=status.HTTP_200_OK)


class PlatformStatsView(APIView):
    """
    Returns global platform KPIs for SaaS owners.
    MRR, ARR, and recognized revenue are derived strictly from configured
    SubscriptionPlan/OrganizationSubscription terms and PAID billing records.
    """
    permission_classes = [IsPlatformSuperAdmin]

    def get(self, request):
        total_tenants = Organization.objects.count()
        active_tenants = Organization.objects.filter(is_active=True).count()
        suspended_tenants = total_tenants - active_tenants

        total_users = User.objects.count()
        active_users = User.objects.filter(is_active=True).count()

        total_properties = Property.all_objects.filter(is_active=True).count()
        total_rooms = Room.objects.filter(is_active=True).count()

        tier_counts = {
            'starter': Organization.objects.filter(subscription_tier='STARTER', is_active=True).count(),
            'professional': Organization.objects.filter(subscription_tier='PROFESSIONAL', is_active=True).count(),
            'enterprise': Organization.objects.filter(subscription_tier='ENTERPRISE', is_active=True).count(),
        }

        rev = SubscriptionService.compute_platform_revenue_metrics()
        db_ok = _check_database_health()

        stats_payload = {
            'total_tenants': total_tenants,
            'active_tenants': active_tenants,
            'suspended_tenants': suspended_tenants,
            'total_users': total_users,
            'active_users': active_users,
            'total_properties': total_properties,
            'total_rooms': total_rooms,
            'tier_counts': tier_counts,
            'paying_tenants': rev['paying_tenants'],
            'trial_tenants': rev['trial_tenants'],
            'recognized_subscription_revenue': rev['recognized_subscription_revenue'],
            'mrr': rev['mrr'],
            'arr': rev['arr'],
            'system_status': 'healthy' if db_ok else 'degraded',
            'database': 'operational' if db_ok else 'unreachable',
            'version': '2.4.0-enterprise',
            'timestamp': timezone.now().isoformat(),
        }

        return Response({
            'success': True,
            'stats': stats_payload,
            **stats_payload
        })


class PlatformTenantViewSet(viewsets.ModelViewSet):
    """
    Cross-Tenant Workspace Provisioning, Subscription & Lifecycle Controller.
    """
    permission_classes = [IsPlatformSuperAdmin]
    queryset = Organization.objects.select_related('subscription__plan').annotate(
        _users_count=Count('users', distinct=True),
        _properties_count=Count('properties_property_set', distinct=True),
    ).order_by('-created_at')
    filterset_fields = ['is_active', 'subscription_tier']
    search_fields = ['name', 'code', 'contact_email']

    def get_serializer_class(self):
        if self.action == 'create':
            return PlatformTenantCreateSerializer
        return PlatformTenantSerializer

    @action(detail=True, methods=['post'], url_path='toggle-status')
    def toggle_status(self, request, pk=None):
        org = self.get_object()
        SubscriptionService.set_organization_active(
            org,
            is_active=not org.is_active,
            actor=request.user,
            reason=request.data.get('reason', ''),
        )
        return Response({
            'success': True,
            'is_active': org.is_active,
            'message': f"Hotel organization '{org.name}' is now {'Active' if org.is_active else 'Suspended'}."
        })

    @action(detail=True, methods=['post'], url_path='set-tier')
    def set_tier(self, request, pk=None):
        org = self.get_object()
        tier = (request.data.get('subscription_tier') or 'ENTERPRISE').upper()
        SubscriptionService.change_plan(
            org,
            target_tier=tier,
            billing_cycle=request.data.get('billing_cycle'),
            actor=request.user,
            check_downgrade_limits=bool(request.data.get('enforce_limits', False)),
        )
        return Response({
            'success': True,
            'subscription_tier': org.subscription_tier.lower(),
            'message': f"Subscription tier for '{org.name}' updated to {tier}."
        })

    @action(detail=True, methods=['get', 'post'], url_path='subscription')
    def subscription(self, request, pk=None):
        org = self.get_object()
        sub = SubscriptionService.ensure_subscription(org)
        if request.method == 'GET':
            return Response({
                'success': True,
                'subscription': OrganizationSubscriptionSerializer(sub).data,
                'entitlements': SubscriptionEntitlementService.get_effective_entitlements(org),
            })

        # Update subscription fields / overrides / lifecycle dates
        allowed_fields = (
            'status', 'billing_cycle', 'contracted_monthly_amount',
            'trial_starts_at', 'trial_ends_at',
            'current_period_start', 'current_period_end', 'expires_at',
            'custom_max_properties', 'custom_max_users', 'custom_max_rooms',
            'custom_enabled_modules', 'custom_feature_flags',
        )
        update_data = {k: request.data[k] for k in allowed_fields if k in request.data}
        if 'plan_code' in request.data:
            plan = SubscriptionPlan.objects.filter(code=str(request.data['plan_code']).upper()).first()
            if not plan:
                return Response({'error': 'Subscription plan code not found.'}, status=status.HTTP_404_NOT_FOUND)
            sub.plan = plan
            org.subscription_tier = plan.code
            org.save(update_fields=['subscription_tier', 'updated_at'])

        for field, val in update_data.items():
            setattr(sub, field, val)
        sub.save()

        if sub.status in ('SUSPENDED', 'CANCELLED', 'EXPIRED') and org.is_active:
            org.is_active = False
            org.save(update_fields=['is_active', 'updated_at'])
        elif sub.status in ('ACTIVE', 'TRIAL') and not org.is_active:
            org.is_active = True
            org.save(update_fields=['is_active', 'updated_at'])

        emit_audit_event(
            action='PLATFORM_SUBSCRIPTION_UPDATED',
            actor=request.user,
            organization=org,
            resource_type='OrganizationSubscription',
            resource_id=str(sub.id),
            metadata={'status': sub.status, 'fields': list(update_data.keys())},
        )
        return Response({
            'success': True,
            'subscription': OrganizationSubscriptionSerializer(sub).data,
            'entitlements': SubscriptionEntitlementService.get_effective_entitlements(org),
        })

    @action(detail=True, methods=['get'], url_path='analytics')
    def analytics(self, request, pk=None):
        org = self.get_object()
        ent = SubscriptionEntitlementService.get_effective_entitlements(org)
        return Response({
            'success': True,
            'organization_id': str(org.id),
            'organization_code': org.code,
            'entitlements': ent,
            'counts': {
                'properties': Property.all_objects.filter(organization=org, is_active=True).count(),
                'users': User.objects.filter(organization=org, is_active=True).count(),
                'rooms': Room.objects.filter(property__organization=org, is_active=True).count(),
                'reservations': Reservation.all_objects.filter(organization=org).count(),
            },
        })


class PlatformPlanViewSet(viewsets.ModelViewSet):
    """Manage centralized SubscriptionPlan pricing, limits, modules, and feature entitlements."""
    permission_classes = [IsPlatformSuperAdmin]
    queryset = SubscriptionPlan.objects.all().order_by('monthly_price', 'code')
    serializer_class = SubscriptionPlanSerializer
    lookup_field = 'code'

    def get_object(self):
        lookup_val = self.kwargs.get(self.lookup_field)
        try:
            uuid.UUID(str(lookup_val))
            return SubscriptionPlan.objects.get(id=lookup_val)
        except (ValueError, TypeError, SubscriptionPlan.DoesNotExist):
            return super().get_object()


class PlatformBillingRecordViewSet(viewsets.ModelViewSet):
    """Manage authoritative SaaS subscription invoices / financial billing records."""
    permission_classes = [IsPlatformSuperAdmin]
    queryset = SubscriptionBillingRecord.objects.select_related('organization', 'subscription').order_by('-created_at')
    serializer_class = SubscriptionBillingRecordSerializer
    filterset_fields = ['organization', 'status', 'currency']

    @action(detail=True, methods=['post'], url_path='mark-paid')
    def mark_paid(self, request, pk=None):
        rec = self.get_object()
        rec.status = 'PAID'
        rec.paid_at = timezone.now()
        rec.save(update_fields=['status', 'paid_at'])
        emit_audit_event(
            action='SUBSCRIPTION_INVOICE_PAID',
            actor=request.user,
            organization=rec.organization,
            resource_type='SubscriptionBillingRecord',
            resource_id=str(rec.id),
            metadata={'invoice_number': rec.invoice_number, 'amount': str(rec.amount)},
        )
        return Response({'success': True, 'record': self.get_serializer(rec).data})


class PlatformUserViewSet(viewsets.ModelViewSet):
    """
    Cross-Tenant Global User Management Controller.
    Enables SuperAdmin user search, role adjustment, and emergency password resets.
    """
    permission_classes = [IsPlatformSuperAdmin]
    queryset = User.objects.all().select_related('organization').order_by('-date_joined')
    serializer_class = PlatformUserSerializer
    filterset_fields = ['is_active', 'role', 'is_staff']
    search_fields = ['email', 'username', 'first_name', 'last_name']

    def create(self, request, *args, **kwargs):
        email = request.data.get('email')
        username = request.data.get('username') or (email.split('@')[0] if email else '')
        password = request.data.get('password')
        first_name = request.data.get('first_name', '')
        last_name = request.data.get('last_name', '')
        role = request.data.get('role', 'FRONT_DESK')
        org_id = request.data.get('organization')
        phone_number = request.data.get('phone_number', '')

        if not email or not password:
            return Response({'error': 'Email and password are required.'}, status=status.HTTP_400_BAD_REQUEST)
        if User.objects.filter(email=email).exists():
            return Response({'error': 'User with this email already exists.'}, status=status.HTTP_400_BAD_REQUEST)

        org = Organization.objects.filter(id=org_id).first() if org_id else None
        if org and role != 'SUPER_ADMIN':
            SubscriptionEntitlementService.assert_can_create_user(org)

        try:
            validate_password(password)
        except DjangoValidationError as exc:
            return Response({'error': exc.messages[0]}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.create_user(
            email=email,
            username=username,
            password=password,
            first_name=first_name,
            last_name=last_name,
            role=role,
            organization=org,
            phone_number=phone_number,
            is_active=True
        )
        emit_audit_event(
            action='PLATFORM_USER_CREATED',
            actor=request.user,
            organization=org,
            resource_type='User',
            resource_id=str(user.id),
            metadata={'role': role},
        )
        serializer = self.get_serializer(user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        user = self.get_object()
        new_password = request.data.get('new_password')
        if not new_password:
            return Response({'success': False, 'error': 'new_password is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(new_password, user)
        except DjangoValidationError as exc:
            return Response(
                {'success': False, 'error': exc.messages[0]},
                status=status.HTTP_400_BAD_REQUEST
            )
        user.set_password(new_password)
        user.save(update_fields=['password'])
        revoke_user_tokens(user=user, bump_version=True)
        emit_audit_event(
            action='PLATFORM_PASSWORD_RESET',
            actor=request.user,
            organization=user.organization,
            resource_type='User',
            resource_id=str(user.id),
        )
        return Response({
            'success': True,
            'message': f"Password for '{user.email}' has been reset successfully."
        })

    @action(detail=True, methods=['post'], url_path='toggle-active')
    def toggle_active(self, request, pk=None):
        user = self.get_object()
        user.is_active = not user.is_active
        user.save(update_fields=['is_active'])
        if not user.is_active:
            revoke_user_tokens(user=user, bump_version=True)
        emit_audit_event(
            action='PLATFORM_USER_ACTIVATED' if user.is_active else 'PLATFORM_USER_DEACTIVATED',
            actor=request.user,
            organization=user.organization,
            resource_type='User',
            resource_id=str(user.id),
        )
        return Response({
            'success': True,
            'is_active': user.is_active,
            'message': f"Account for '{user.email}' is now {'Active' if user.is_active else 'Locked'}."
        })

    @action(detail=True, methods=['post'], url_path='assign-tenant')
    def assign_tenant(self, request, pk=None):
        user = self.get_object()
        org_id = request.data.get('organization_id')
        role = request.data.get('role', user.role)

        org = Organization.objects.filter(id=org_id).first() if org_id else None
        user.organization = org
        user.role = role
        user.save(update_fields=['organization', 'role'])
        revoke_user_tokens(user=user, bump_version=True)
        emit_audit_event(
            action='PLATFORM_USER_TENANT_ASSIGNED',
            actor=request.user,
            organization=org,
            resource_type='User',
            resource_id=str(user.id),
            metadata={'role': role},
        )

        return Response({
            'success': True,
            'message': f"User '{user.email}' assigned to '{org.name if org else 'None'}' with role '{role}'."
        })


class PlatformAuditLogViewSet(APIView):
    """
    Persisted chronological security and operational audit stream for SaaS Owners.
    """
    permission_classes = [IsPlatformSuperAdmin]

    def get(self, request):
        qs = PlatformAuditLog.objects.select_related('organization', 'actor').order_by('-timestamp')
        action_filter = request.query_params.get('action')
        resource_filter = request.query_params.get('resource_type')
        org_id = request.query_params.get('organization_id')
        if action_filter:
            qs = qs.filter(action=action_filter)
        if resource_filter:
            qs = qs.filter(resource_type=resource_filter)
        if org_id:
            qs = qs.filter(organization_id=org_id)

        records = list(qs[:50])
        serialized = PlatformAuditLogSerializer(records, many=True).data
        return Response({'success': True, 'count': len(serialized), 'results': serialized})


class PlatformSystemHealthView(APIView):
    """
    Live infrastructure health check for SaaS Owners (real DB + cache probes).
    """
    permission_classes = [IsPlatformSuperAdmin]

    def get(self, request):
        db_ok = _check_database_health()
        cache_ok = _check_cache_health()

        return Response({
            'status': 'healthy' if (db_ok and cache_ok) else 'degraded',
            'database': 'operational' if db_ok else 'unreachable',
            'cache': 'operational' if cache_ok else 'unavailable',
            'version': '2.4.0-enterprise',
            'timestamp': timezone.now().isoformat(),
        })
