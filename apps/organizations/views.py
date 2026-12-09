"""
Organization serializers and viewsets.
"""
from django.db.models import Count
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from common.permissions import IsOrganizationAdmin, IsSuperAdmin
from common.tenancy.access import resolve_effective_organization
from .models import Organization, SubscriptionBillingRecord
from .serializers import OrganizationSerializer, SubscriptionBillingRecordSerializer
from .services import SubscriptionEntitlementService, SubscriptionService


class OrganizationViewSet(viewsets.ModelViewSet):
    queryset = Organization.objects.annotate(
        _users_count=Count('users', distinct=True),
        _properties_count=Count('properties_property_set', distinct=True),
    ).order_by('-created_at')
    serializer_class = OrganizationSerializer
    permission_classes = [IsSuperAdmin]
    filterset_fields = ['is_active', 'subscription_tier']
    search_fields = ['name', 'code', 'contact_email']

    def create(self, request, *args, **kwargs):
        admin_email = request.data.get('admin_email')
        admin_password = request.data.get('admin_password')
        admin_first_name = request.data.get('admin_first_name', '')
        admin_last_name = request.data.get('admin_last_name', '')
        admin_username = request.data.get('admin_username')

        response = super().create(request, *args, **kwargs)
        if response.status_code == status.HTTP_201_CREATED:
            org_id = response.data.get('id')
            org = Organization.objects.filter(id=org_id).first()
            if org:
                SubscriptionService.ensure_subscription(org)
            if org and admin_email and admin_password and not __import__('apps.accounts.models', fromlist=['User']).User.objects.filter(email=admin_email).exists():
                from apps.accounts.models import User
                import uuid
                fallback_username = admin_email.split('@')[0]
                if User.objects.filter(username=fallback_username).exists():
                    fallback_username = f"{fallback_username}_{org.code.replace('-', '_')}"
                username_to_use = admin_username or fallback_username
                if User.objects.filter(username=username_to_use).exists():
                    username_to_use = f"{username_to_use}_{uuid.uuid4().hex[:6]}"
                User.objects.create_user(
                    email=admin_email,
                    username=username_to_use,
                    password=admin_password,
                    first_name=admin_first_name,
                    last_name=admin_last_name,
                    organization=org,
                    role='ORG_ADMIN',
                    is_staff=True
                )
        return response

    @action(detail=True, methods=['post'], url_path='toggle-status')
    def toggle_status(self, request, pk=None):
        org = self.get_object()
        SubscriptionService.set_organization_active(org, is_active=not org.is_active, actor=request.user)
        return Response({
            'success': True,
            'is_active': org.is_active,
            'message': f"Client {org.name} status updated to {'Active' if org.is_active else 'Suspended'}."
        })

    @action(detail=True, methods=['post'], url_path='set-tier')
    def set_tier(self, request, pk=None):
        org = self.get_object()
        tier = (request.data.get('subscription_tier') or 'ENTERPRISE').upper()
        billing_cycle = request.data.get('billing_cycle')
        check_limits = bool(request.data.get('enforce_limits', False))
        SubscriptionService.change_plan(
            org,
            target_tier=tier,
            billing_cycle=billing_cycle,
            actor=request.user,
            check_downgrade_limits=check_limits,
        )
        return Response({
            'success': True,
            'subscription_tier': org.subscription_tier.lower(),
            'message': f"Client {org.name} subscription plan set to {tier}."
        })

    @action(detail=False, methods=['post'], url_path='switch-plan', permission_classes=[IsOrganizationAdmin])
    def switch_plan(self, request):
        tier = (request.data.get('subscription_tier') or '').upper()
        if not tier:
            return Response(
                {'success': False, 'error': 'subscription_tier is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Permit ORG_ADMIN recovery of suspended/expired organizations
        org = resolve_effective_organization(request.user)
        if not org and getattr(request.user, 'role', '') == 'ORG_ADMIN':
            org = getattr(request.user, 'organization', None)
        if not org:
            return Response(
                {'success': False, 'error': 'Active organization context is required.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        sub = SubscriptionService.change_plan(
            org,
            target_tier=tier,
            billing_cycle=request.data.get('billing_cycle'),
            actor=request.user,
            check_downgrade_limits=True,
        )
        ent = SubscriptionEntitlementService.get_effective_entitlements(org)
        return Response({
            'success': True,
            'message': f"Organization subscription updated to {tier}.",
            'subscription_tier': tier.lower(),
            'subscription_status': sub.status,
            'organization_id': str(org.id),
            'entitlements': ent,
        })

    @action(detail=False, methods=['get'], url_path='subscription', permission_classes=[IsOrganizationAdmin])
    def subscription(self, request):
        org = resolve_effective_organization(request.user)
        if not org and getattr(request.user, 'role', '') == 'ORG_ADMIN':
            org = getattr(request.user, 'organization', None)
        if not org:
            return Response(
                {'success': False, 'error': 'Active organization context is required.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        from apps.properties.models import Property
        from apps.accounts.models import User
        from apps.rooms.models import Room

        ent = SubscriptionEntitlementService.get_effective_entitlements(org)
        records = SubscriptionBillingRecord.objects.filter(organization=org)[:12]
        return Response({
            'success': True,
            'organization_id': str(org.id),
            'organization_name': org.name,
            'is_active': org.is_active,
            'entitlements': ent,
            'usage': {
                'properties': Property.all_objects.filter(organization=org, is_active=True).count(),
                'users': User.objects.filter(organization=org, is_active=True).count(),
                'rooms': Room.objects.filter(property__organization=org, is_active=True).count(),
            },
            'billing_records': SubscriptionBillingRecordSerializer(records, many=True).data,
        })
