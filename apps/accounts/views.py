"""
Accounts views for authentication, token refresh, and user management.
"""
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView
from common.permissions import IsOrganizationAdmin
from .models import User
from .serializers import UserSerializer, CustomTokenObtainPairSerializer


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK:
            access_token = response.data.get('access')
            refresh_token = response.data.get('refresh')
            # SECURITY: Use secure cookie settings
            # In production (behind HTTPS proxy), secure=True and SameSite=Strict
            # In development, secure=False but SameSite=Lax for localhost
            from django.conf import settings
            is_production = not settings.DEBUG
            if access_token:
                response.set_cookie(
                    'access_token',
                    access_token,
                    httponly=True,
                    secure=is_production,
                    samesite='Strict' if is_production else 'Lax',
                    max_age=3600  # 1 hour
                )
            if refresh_token:
                response.set_cookie(
                    'refresh_token',
                    refresh_token,
                    httponly=True,
                    secure=is_production,
                    samesite='Strict' if is_production else 'Lax',
                    max_age=7 * 86400  # 7 days
                )
        return response


class CurrentUserView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = UserSerializer

    def get(self, request):
        serializer = UserSerializer(request.user)
        user = request.user
        org = user.organization

        # SECURITY: Fail closed if no organization - user must be associated with an org
        if not org:
            return Response(
                {'success': False, 'error': {'code': 'NO_ORGANIZATION', 'message': 'User has no associated organization. Contact platform administrator.'}},
                status=status.HTTP_403_FORBIDDEN
            )

        active_tenant = {
            'id': str(org.id),
            'name': org.name,
            'slug': org.code.lower() if org.code else '',
            'code': org.code if org.code else '',
            'institution_type': 'luxury_hospitality_chain',
            'subscription_tier': org.subscription_tier.lower() if org.subscription_tier else 'enterprise',
            'is_default': True,
        }

        user_data = serializer.data
        user_data['role'] = user.role
        user_data['is_staff'] = user.is_staff
        user_data['is_superuser'] = user.is_superuser

        return Response({
            'success': True,
            'user': user_data,
            'active_tenant': active_tenant,
            'accessible_tenants': [active_tenant],
            'permissions': ['*'] if user.is_superuser else [f"{user.role.lower()}:manage", 'rooms:view', 'reservations:view', 'folios:view']
        })


class RegisterView(APIView):
    """
    Public registration endpoint.
    - Creates ORG_ADMIN users for new organizations.
    - NEVER creates SUPER_ADMIN users (platform admin only).
    - Requires explicit organization details - no fallback to existing orgs.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get('email') or request.data.get('admin_email')
        password = request.data.get('password') or request.data.get('admin_password')
        username = request.data.get('username') or request.data.get('admin_username') or (email.split('@')[0] if email else None)
        first_name = request.data.get('first_name') or request.data.get('admin_first_name', '')
        last_name = request.data.get('last_name') or request.data.get('admin_last_name', '')
        org_name = request.data.get('organization_name') or request.data.get('institution_name') or request.data.get('name')
        org_code = request.data.get('organization_code') or request.data.get('slug') or request.data.get('code')
        # SECURITY: Ignore role from request - public registration only creates ORG_ADMIN
        # SUPER_ADMIN can only be created by platform administrators via Django admin or management command
        subscription_tier = (request.data.get('subscription_tier') or 'ENTERPRISE').upper()

        if not email or not password:
            return Response({'success': False, 'error': 'Email and password are required.'}, status=status.HTTP_400_BAD_REQUEST)

        if not org_name:
            return Response({'success': False, 'error': 'Organization name is required for registration.'}, status=status.HTTP_400_BAD_REQUEST)

        if User.objects.filter(email=email).exists():
            return Response({'success': False, 'error': 'A user with this email already exists.'}, status=status.HTTP_400_BAD_REQUEST)

        # Create organization - required, no fallback
        import uuid
        from apps.organizations.models import Organization
        code_to_use = org_code or org_name.lower().replace(' ', '-')
        if Organization.objects.filter(code=code_to_use).exists():
            code_to_use = f"{code_to_use}-{uuid.uuid4().hex[:4]}"
        org = Organization.objects.create(
            name=org_name,
            code=code_to_use,
            contact_email=email,
            subscription_tier=subscription_tier
        )

        if User.objects.filter(username=username).exists():
            username = f"{username}_{uuid.uuid4().hex[:4]}"

        # SECURITY: Force ORG_ADMIN role for public registration
        user = User.objects.create_user(
            email=email,
            username=username,
            password=password,
            first_name=first_name,
            last_name=last_name,
            organization=org,
            role='ORG_ADMIN',  # Hardcoded - never trust client-provided role
            is_staff=True  # ORG_ADMIN needs staff access for admin panel
        )

        active_tenant = {
            'id': str(org.id),
            'name': org.name,
            'slug': org.code.lower(),
            'code': org.code,
            'institution_type': 'luxury_hospitality_chain',
            'subscription_tier': org.subscription_tier.lower(),
            'is_default': True,
        }

        return Response({
            'success': True,
            'message': 'Account registered successfully.',
            'user': {
                'id': str(user.id),
                'email': user.email,
                'username': user.username,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'full_name': user.full_name,
                'role': user.role,
                'organization_id': str(org.id),
                'organization_name': org.name,
            },
            'active_tenant': active_tenant
        }, status=status.HTTP_201_CREATED)


class LogoutView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        response = Response({
            'success': True,
            'message': 'Logged out successfully.'
        })
        response.delete_cookie('access_token')
        response.delete_cookie('refresh_token')
        return response


class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        old_password = request.data.get('old_password')
        new_password = request.data.get('new_password')
        if not old_password or not new_password:
            return Response(
                {'success': False, 'error': {'code': 'MISSING_FIELDS', 'message': 'old_password and new_password are required.'}},
                status=status.HTTP_400_BAD_REQUEST
            )
        if not user.check_password(old_password):
            return Response(
                {'success': False, 'error': {'code': 'INVALID_PASSWORD', 'message': 'Current password does not match.'}},
                status=status.HTTP_400_BAD_REQUEST
            )
        if len(new_password) < 6:
            return Response(
                {'success': False, 'error': {'code': 'WEAK_PASSWORD', 'message': 'New password must be at least 6 characters.'}},
                status=status.HTTP_400_BAD_REQUEST
            )
        user.set_password(new_password)
        user.save()
        return Response({'success': True, 'message': 'Password updated successfully.'})


class SwitchTenantView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        tenant_id = request.data.get('tenant_id')
        if not tenant_id:
            return Response(
                {'success': False, 'error': {'code': 'MISSING_FIELD', 'message': 'tenant_id is required'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        from apps.organizations.models import Organization
        user = request.user
        is_platform_admin = user.is_superuser or user.role == 'SUPER_ADMIN'

        if is_platform_admin:
            org = Organization.objects.filter(id=tenant_id, is_active=True).first()
        else:
            # Regular users can only switch to their own organization
            org_qs = Organization.objects.filter(id=tenant_id)
            if user.organization_id:
                org_qs = org_qs.filter(id=user.organization_id)
            org = org_qs.first()

        if not org:
            return Response(
                {'success': False, 'error': {'code': 'NOT_FOUND', 'message': 'Organization not found or access denied'}},
                status=status.HTTP_404_NOT_FOUND
            )

        active_tenant = {
            'id': str(org.id),
            'name': org.name,
            'slug': org.code.lower() if org.code else '',
            'code': org.code if org.code else '',
            'institution_type': 'luxury_hospitality_chain',
            'subscription_tier': org.subscription_tier.lower() if org.subscription_tier else 'enterprise',
            'is_default': True,
        }
        return Response({
            'success': True,
            'active_tenant': active_tenant,
            'message': f"Switched active tenant to {active_tenant['name']}"
        })


class HealthCheckView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        from django.db import connection
        from datetime import datetime, timezone
        db_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:
            db_ok = False

        return Response({
            'success': True,
            'status': 'healthy' if db_ok else 'degraded',
            'database': 'operational' if db_ok else 'unreachable',
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'service': 'OmniHospitalManagement Backend API',
            'version': '1.0.0'
        })


class TenantViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def list(self, request):
        from apps.organizations.models import Organization
        user = request.user
        if not user.is_authenticated:
            return Response(
                {'error': 'Authentication required'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        is_platform_admin = user.is_superuser or user.role == 'SUPER_ADMIN'

        if is_platform_admin:
            orgs = Organization.objects.filter(is_active=True)
        else:
            # Regular users only see their own organization
            orgs = Organization.objects.filter(id=user.organization_id) if user.organization_id else Organization.objects.none()

        data = [{
            'id': str(o.id),
            'name': o.name,
            'slug': o.code.lower(),
            'code': o.code,
            'contact_email': o.contact_email,
            'currency': getattr(o, 'currency', 'USD'),
            'institution_type': 'luxury_hospitality_chain',
            'subscription_tier': getattr(o, 'subscription_tier', 'ENTERPRISE').lower(),
            'is_default': True,
        } for o in orgs]

        return Response(data)

    def retrieve(self, request, pk=None):
        if pk == 'current':
            return self.current(request)

        from apps.organizations.models import Organization
        user = request.user
        is_platform_admin = user.is_superuser or user.role == 'SUPER_ADMIN'

        if is_platform_admin:
            org = Organization.objects.filter(id=pk).first()
        else:
            # Regular users can only retrieve their own org
            org_qs = Organization.objects.filter(id=pk)
            if user.organization_id:
                org_qs = org_qs.filter(id=user.organization_id)
            org = org_qs.first()

        if not org:
            return Response(
                {'error': 'Organization not found or access denied'},
                status=status.HTTP_404_NOT_FOUND
            )
        return Response({
            'id': str(org.id),
            'name': org.name,
            'slug': org.code.lower(),
            'code': org.code,
            'contact_email': org.contact_email,
            'currency': getattr(org, 'currency', 'USD'),
            'subscription_tier': getattr(org, 'subscription_tier', 'ENTERPRISE').lower(),
        })

    def current(self, request):
        from apps.organizations.models import Organization
        user = request.user
        if not user.is_authenticated:
            return Response(
                {'error': 'Authentication required'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        org = getattr(user, 'organization', None)
        if not org:
            return Response(
                {'error': 'User has no associated organization'},
                status=status.HTTP_403_FORBIDDEN
            )
        return Response({
            'id': str(org.id),
            'name': org.name,
            'slug': org.code.lower(),
            'code': org.code,
            'contact_email': org.contact_email,
            'currency': getattr(org, 'currency', 'USD'),
            'institution_type': 'luxury_hospitality_chain',
            'subscription_tier': getattr(org, 'subscription_tier', 'ENTERPRISE').lower(),
            'is_default': True,
        })


class UserViewSet(viewsets.ModelViewSet):
    serializer_class = UserSerializer
    permission_classes = [IsOrganizationAdmin]
    filterset_fields = ['role', 'is_active', 'organization']
    search_fields = ['email', 'username', 'first_name', 'last_name']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return User.objects.none()
        if user.is_superuser or getattr(user, 'role', '') == 'SUPER_ADMIN':
            return User.objects.all().select_related('organization').order_by('-date_joined')
        if getattr(user, 'organization', None):
            return User.objects.filter(organization=user.organization).select_related('organization').order_by('-date_joined')
        return User.objects.none()

    @action(detail=True, methods=['post'], url_path='toggle-active')
    def toggle_active(self, request, pk=None):
        target_user = self.get_object()
        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=['is_active'])
        return Response({
            'success': True,
            'is_active': target_user.is_active,
            'message': f"User {target_user.email} is now {'Active' if target_user.is_active else 'Deactivated'}."
        })

    @action(detail=True, methods=['post'], url_path='toggle-status')
    def toggle_status(self, request, pk=None):
        return self.toggle_active(request, pk)

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        password = request.data.get('new_password') or request.data.get('password')
        if not password or len(password) < 6:
            return Response({'success': False, 'error': 'Password must be at least 6 characters.'}, status=status.HTTP_400_BAD_REQUEST)
        target_user = self.get_object()
        target_user.set_password(password)
        target_user.save()
        return Response({
            'success': True,
            'message': f"Password for {target_user.email} has been updated."
        })
