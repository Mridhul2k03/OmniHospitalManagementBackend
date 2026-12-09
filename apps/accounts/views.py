"""
Accounts views for authentication, token refresh, and user management.
"""
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from common.auditing import emit_audit_event
from common.context import get_current_property, get_current_tenant
from common.permissions import IsOrganizationAdmin
from common.tenancy.access import (
    get_authorized_property_ids,
    resolve_effective_organization,
    user_has_property_access,
)
from .authentication import enforce_csrf_for_cookie_request
from .capabilities import get_user_context_capabilities
from .models import User, UserRoleAssignment
from .serializers import (
    UserSerializer,
    UserRoleAssignmentSerializer,
    CustomTokenObtainPairSerializer,
    CustomTokenRefreshSerializer,
    SendOTPSerializer,
    VerifyOTPSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
)
from .services import (
    OTPService,
    OTP_VERIFICATION_TOKEN_TTL_SECONDS,
    mask_target,
    normalize_phone,
    normalize_target,
    revoke_user_tokens,
)


def _set_auth_cookies(response, access_token=None, refresh_token=None):
    is_production = not settings.DEBUG
    samesite = getattr(settings, 'AUTH_COOKIE_SAMESITE', 'Strict' if is_production else 'Lax')
    if access_token:
        response.set_cookie(
            'access_token',
            access_token,
            httponly=True,
            secure=is_production,
            samesite=samesite,
            max_age=int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds()),
        )
    if refresh_token:
        response.set_cookie(
            'refresh_token',
            refresh_token,
            httponly=True,
            secure=is_production,
            samesite=samesite,
            max_age=int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds()),
        )


def _clear_auth_cookies(response):
    response.delete_cookie('access_token')
    response.delete_cookie('refresh_token')


class CustomTokenObtainPairView(TokenObtainPairView):
    authentication_classes = []
    serializer_class = CustomTokenObtainPairSerializer
    throttle_scope = 'auth_login'

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK:
            _set_auth_cookies(
                response,
                access_token=response.data.get('access'),
                refresh_token=response.data.get('refresh'),
            )
        return response


class CookieTokenRefreshView(TokenRefreshView):
    """
    Rotates refresh tokens & issues new access tokens.
    Accepts `refresh` from request body or HttpOnly `refresh_token` cookie.
    Cookie-only refresh requests enforce CSRF validation.
    """
    authentication_classes = []
    serializer_class = CustomTokenRefreshSerializer

    def post(self, request, *args, **kwargs):
        data = dict(request.data) if hasattr(request, 'data') and request.data else {}
        body_refresh = data.get('refresh')
        cookie_refresh = request.COOKIES.get('refresh_token')
        if not body_refresh and cookie_refresh:
            enforce_csrf_for_cookie_request(request)
            data['refresh'] = cookie_refresh

        serializer = self.get_serializer(data=data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise InvalidToken(exc.args[0])

        response = Response(serializer.validated_data, status=status.HTTP_200_OK)
        _set_auth_cookies(
            response,
            access_token=response.data.get('access'),
            refresh_token=response.data.get('refresh'),
        )
        return response


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CSRFTokenView(APIView):
    """Sets Django CSRF cookie for SPA clients using HttpOnly cookie authentication."""
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({'success': True, 'message': 'CSRF cookie initialized.'})


class CurrentUserView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = UserSerializer

    def get(self, request):
        serializer = UserSerializer(request.user, context={'request': request})
        user = request.user
        org = resolve_effective_organization(user)
        if not org and getattr(user, 'role', '') == 'ORG_ADMIN':
            org = getattr(user, 'organization', None)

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

        from apps.properties.models import Property
        props_qs = Property.all_objects.filter(organization=org, is_active=True).order_by('name')
        allowed_prop_ids = get_authorized_property_ids(user, org, ignore_active_property=True)
        if allowed_prop_ids is not None:
            props_qs = props_qs.filter(id__in=allowed_prop_ids) if allowed_prop_ids else props_qs.none()

        accessible_properties = [
            {
                'id': str(p.id),
                'name': p.name,
                'code': p.code,
                'organization_id': str(p.organization_id),
            }
            for p in props_qs
        ]
        ctx_prop = get_current_property()
        active_property = (
            {
                'id': str(ctx_prop.id),
                'name': ctx_prop.name,
                'code': ctx_prop.code,
                'organization_id': str(ctx_prop.organization_id),
            }
            if ctx_prop and ctx_prop.organization_id == org.id
            else None
        )

        caps = get_user_context_capabilities(user, org)

        user_data = serializer.data
        user_data['role'] = user.role
        user_data['roles'] = caps['roles']
        user_data['is_staff'] = user.is_staff
        user_data['is_superuser'] = user.is_superuser
        user_data['is_email_verified'] = user.is_email_verified
        user_data['is_phone_verified'] = user.is_phone_verified
        user_data['assigned_property_ids'] = [p['id'] for p in accessible_properties]

        return Response({
            'success': True,
            'user': user_data,
            'organization': active_tenant,
            'active_tenant': active_tenant,
            'accessible_tenants': [active_tenant],
            'active_property': active_property,
            'accessible_properties': accessible_properties,
            'roles': caps['roles'],
            'scoped_roles': caps['scoped_roles'],
            'permissions': caps['permissions'],
            'resource_matrix': caps['resource_matrix'],
            'enabled_modules': caps['enabled_modules'],
            'allowed_routes': caps['allowed_routes'],
            'scopes': caps['scopes'],
        })


class EffectivePermissionsView(APIView):
    """
    Returns effective roles, resource/action permission matrix, enabled modules,
    and authorized scopes for frontend UI/route hydration.
    GET /api/v1/auth/permissions/
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        org = resolve_effective_organization(user)
        if not org and not (user.is_superuser or getattr(user, 'role', '') == 'SUPER_ADMIN'):
            return Response(
                {'success': False, 'error': {'code': 'NO_ORGANIZATION', 'message': 'Active organization context required.'}},
                status=status.HTTP_403_FORBIDDEN,
            )
        caps = get_user_context_capabilities(user, org)
        return Response({'success': True, **caps})


class SendRegistrationOTPView(APIView):
    """
    Send a 6-digit OTP verification code to an email address or phone number before registration.
    POST /api/v1/auth/register/send-otp/
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    serializer_class = SendOTPSerializer
    throttle_scope = 'auth_otp'

    def post(self, request):
        channel = request.data.get('channel')
        email = request.data.get('email') or request.data.get('admin_email')
        phone = request.data.get('phone_number') or request.data.get('phone') or request.data.get('admin_phone')
        purpose = (request.data.get('purpose') or 'register').strip().lower()

        resolved_channel, target = normalize_target(channel=channel, email=email, phone=phone)
        result = OTPService.send_otp(channel=resolved_channel, target=target, purpose=purpose)

        return Response({
            'success': True,
            'message': f"Verification code sent via {resolved_channel}.",
            **result,
        }, status=status.HTTP_200_OK)


class VerifyRegistrationOTPView(APIView):
    """
    Verify a 6-digit OTP code and issue a short-lived verification_token for registration submission.
    POST /api/v1/auth/register/verify-otp/
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    serializer_class = VerifyOTPSerializer
    throttle_scope = 'auth_otp'

    def post(self, request):
        channel = request.data.get('channel')
        email = request.data.get('email') or request.data.get('admin_email')
        phone = request.data.get('phone_number') or request.data.get('phone') or request.data.get('admin_phone')
        otp_code = request.data.get('otp') or request.data.get('code') or request.data.get('otp_code')
        purpose = (request.data.get('purpose') or 'register').strip().lower()

        resolved_channel, target = normalize_target(channel=channel, email=email, phone=phone)
        record = OTPService.verify_otp(channel=resolved_channel, target=target, otp_code=otp_code, purpose=purpose)
        ttl = int(getattr(settings, 'OTP_VERIFICATION_TOKEN_TTL_SECONDS', OTP_VERIFICATION_TOKEN_TTL_SECONDS))

        return Response({
            'success': True,
            'verified': True,
            'channel': resolved_channel,
            'target': mask_target(resolved_channel, target),
            'verification_token': str(record.verification_token),
            'expires_in_seconds': ttl,
            'message': f"{resolved_channel.title()} verified successfully.",
        }, status=status.HTTP_200_OK)


class RegisterView(APIView):
    """
    Public registration endpoint with mandatory email/phone OTP verification.
    - Accepts either a pre-verified `verification_token` (from /register/verify-otp/) or inline `otp`.
    - Creates ORG_ADMIN users for new organizations.
    - NEVER creates SUPER_ADMIN users (platform admin only).
    - Requires explicit organization details - no fallback to existing orgs.
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = (request.data.get('email') or request.data.get('admin_email') or '').strip().lower()
        password = request.data.get('password') or request.data.get('admin_password')
        username = request.data.get('username') or request.data.get('admin_username') or (email.split('@')[0] if email else None)
        first_name = request.data.get('first_name') or request.data.get('admin_first_name', '')
        last_name = request.data.get('last_name') or request.data.get('admin_last_name', '')
        phone_number = request.data.get('phone_number') or request.data.get('phone') or request.data.get('admin_phone', '')
        org_name = request.data.get('organization_name') or request.data.get('institution_name') or request.data.get('name')
        org_code = request.data.get('organization_code') or request.data.get('slug') or request.data.get('code')
        verification_token = request.data.get('verification_token')
        otp_code = request.data.get('otp') or request.data.get('otp_code')
        otp_channel = request.data.get('otp_channel') or request.data.get('channel')
        # SECURITY: Ignore role from request - public registration only creates ORG_ADMIN
        subscription_tier = (request.data.get('subscription_tier') or 'ENTERPRISE').upper()
        if subscription_tier not in ('STARTER', 'PROFESSIONAL', 'ENTERPRISE'):
            subscription_tier = 'ENTERPRISE'

        if not email or not password:
            return Response({'success': False, 'error': 'Email and password are required.'}, status=status.HTTP_400_BAD_REQUEST)

        if not org_name:
            return Response({'success': False, 'error': 'Organization name is required for registration.'}, status=status.HTTP_400_BAD_REQUEST)

        norm_phone = normalize_phone(phone_number) if phone_number else ''

        if User.objects.filter(email__iexact=email).exists():
            return Response({'success': False, 'error': 'A user with this email already exists.'}, status=status.HTTP_400_BAD_REQUEST)

        if norm_phone and User.objects.filter(phone_number=norm_phone).exists():
            return Response({'success': False, 'error': 'A user with this phone number already exists.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_password(password)
        except DjangoValidationError as exc:
            return Response(
                {'success': False, 'error': exc.messages[0] if exc.messages else 'Password does not meet security requirements.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        import uuid
        from apps.organizations.models import Organization

        with transaction.atomic():
            email_verified, phone_verified = OTPService.consume_registration_verification(
                email=email,
                phone_number=norm_phone or None,
                verification_token=verification_token,
                otp=otp_code,
                otp_channel=otp_channel,
            )

            code_to_use = org_code or org_name.lower().replace(' ', '-')
            if Organization.objects.filter(code=code_to_use).exists():
                code_to_use = f"{code_to_use}-{uuid.uuid4().hex[:4]}"
            org = Organization.objects.create(
                name=org_name,
                code=code_to_use,
                contact_email=email,
                contact_phone=norm_phone,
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
                phone_number=norm_phone,
                organization=org,
                role='ORG_ADMIN',
                is_staff=True,
                is_email_verified=email_verified,
                is_phone_verified=phone_verified,
            )

        refresh = CustomTokenObtainPairSerializer.get_token(user)
        access_token = str(refresh.access_token)
        refresh_token = str(refresh)

        active_tenant = {
            'id': str(org.id),
            'name': org.name,
            'slug': org.code.lower(),
            'code': org.code,
            'institution_type': 'luxury_hospitality_chain',
            'subscription_tier': org.subscription_tier.lower(),
            'is_default': True,
        }

        caps = get_user_context_capabilities(user, org)
        emit_audit_event(
            action='ORG_REGISTERED',
            actor=user,
            organization=org,
            resource_type='Organization',
            resource_id=str(org.id),
            metadata={'email_verified': user.is_email_verified, 'phone_verified': user.is_phone_verified},
        )

        response = Response({
            'success': True,
            'message': 'Account registered and verified successfully.',
            'access': access_token,
            'refresh': refresh_token,
            'user': {
                'id': str(user.id),
                'email': user.email,
                'username': user.username,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'full_name': user.full_name,
                'phone_number': user.phone_number,
                'role': user.role,
                'roles': caps['roles'],
                'is_email_verified': user.is_email_verified,
                'is_phone_verified': user.is_phone_verified,
                'organization_id': str(org.id),
                'organization_name': org.name,
            },
            'organization': active_tenant,
            'active_tenant': active_tenant,
            'roles': caps['roles'],
            'permissions': caps['permissions'],
            'enabled_modules': caps['enabled_modules'],
        }, status=status.HTTP_201_CREATED)

        _set_auth_cookies(response, access_token=access_token, refresh_token=refresh_token)
        return response


class LogoutView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        body_refresh = request.data.get('refresh') if hasattr(request, 'data') else None
        cookie_refresh = request.COOKIES.get('refresh_token')
        logout_all = bool(request.data.get('logout_all', False)) if hasattr(request, 'data') else False

        if not body_refresh and cookie_refresh:
            enforce_csrf_for_cookie_request(request)

        refresh_to_revoke = body_refresh or cookie_refresh
        user = request.user if getattr(request.user, 'is_authenticated', False) else None
        revoke_user_tokens(
            user=user if logout_all else None,
            refresh_token_str=refresh_to_revoke,
            bump_version=logout_all,
        )

        if user:
            emit_audit_event(
                action='USER_LOGOUT',
                actor=user,
                organization=getattr(user, 'organization', None),
                resource_type='User',
                resource_id=str(user.id),
                metadata={'logout_all': logout_all},
            )

        response = Response({
            'success': True,
            'message': 'Logged out successfully.'
        })
        _clear_auth_cookies(response)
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
        try:
            validate_password(new_password, user)
        except DjangoValidationError as exc:
            return Response(
                {'success': False, 'error': {'code': 'WEAK_PASSWORD', 'message': exc.messages[0] if exc.messages else 'Password does not meet complexity requirements.'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        user.set_password(new_password)
        user.save(update_fields=['password'])
        revoke_user_tokens(user=user, bump_version=True)
        emit_audit_event(
            action='PASSWORD_CHANGED',
            actor=user,
            organization=getattr(user, 'organization', None),
            resource_type='User',
            resource_id=str(user.id),
        )
        response = Response({'success': True, 'message': 'Password updated successfully. All active sessions have been revoked.'})
        _clear_auth_cookies(response)
        return response


class PasswordResetRequestView(APIView):
    """
    Request an OTP verification code to reset a forgotten password via email or phone.
    POST /api/v1/auth/password-reset/request/
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    serializer_class = PasswordResetRequestSerializer
    throttle_scope = 'auth_otp'

    def post(self, request):
        channel = request.data.get('channel')
        email = request.data.get('email')
        phone = request.data.get('phone_number') or request.data.get('phone')

        resolved_channel, target = normalize_target(channel=channel, email=email, phone=phone)
        result = OTPService.send_otp(channel=resolved_channel, target=target, purpose='password_reset')
        emit_audit_event(
            action='PASSWORD_RESET_REQUESTED',
            resource_type='User',
            resource_id=result['target'],
            metadata={'channel': resolved_channel},
        )
        return Response({
            'success': True,
            'message': f"If an active account exists for {result['target']}, a password reset code has been sent via {resolved_channel}.",
            **result,
        }, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """
    Confirm password reset with verified OTP/verification_token and set new password.
    POST /api/v1/auth/password-reset/confirm/
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    serializer_class = PasswordResetConfirmSerializer
    throttle_scope = 'auth_otp'

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        new_password = data['new_password']
        otp_code = data.get('otp') or data.get('otp_code') or request.data.get('code')
        verification_token = data.get('verification_token')

        # Validate basic password policy before consuming OTP when possible
        try:
            validate_password(new_password)
        except DjangoValidationError as exc:
            return Response(
                {'success': False, 'error': {'code': 'WEAK_PASSWORD', 'message': exc.messages[0] if exc.messages else 'Password does not meet complexity requirements.'}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            user = OTPService.consume_password_reset_verification(
                email=data.get('email') or None,
                phone_number=data.get('phone_number') or data.get('phone') or None,
                verification_token=verification_token or None,
                otp=otp_code or None,
                otp_channel=data.get('channel') or None,
            )
            try:
                validate_password(new_password, user)
            except DjangoValidationError as exc:
                return Response(
                    {'success': False, 'error': {'code': 'WEAK_PASSWORD', 'message': exc.messages[0] if exc.messages else 'Password does not meet complexity requirements.'}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.set_password(new_password)
            user.save(update_fields=['password'])

        revoke_user_tokens(user=user, bump_version=True)
        emit_audit_event(
            action='PASSWORD_RESET_COMPLETED',
            actor=user,
            organization=getattr(user, 'organization', None),
            resource_type='User',
            resource_id=str(user.id),
        )
        response = Response({'success': True, 'message': 'Password reset successful. All prior sessions have been revoked.'})
        _clear_auth_cookies(response)
        return response


class SwitchTenantView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        tenant_id = request.data.get('tenant_id')
        if not tenant_id:
            return Response(
                {'success': False, 'error': {'code': 'MISSING_FIELD', 'message': 'tenant_id is required'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        import uuid
        from apps.organizations.models import Organization
        user = request.user
        is_platform_admin = user.is_superuser or user.role == 'SUPER_ADMIN'

        try:
            lookup = {'id': uuid.UUID(str(tenant_id))}
        except (ValueError, TypeError):
            lookup = {'code__iexact': str(tenant_id).strip()}

        if is_platform_admin:
            org = Organization.objects.filter(**lookup, is_active=True).first()
            if not org:
                return Response(
                    {'success': False, 'error': {'code': 'NOT_FOUND', 'message': 'Organization not found or inactive'}},
                    status=status.HTTP_404_NOT_FOUND
                )
            emit_audit_event(
                action='SUPERADMIN_CROSS_TENANT_ACCESS',
                actor=user,
                organization=org,
                resource_type='Organization',
                resource_id=str(org.id),
                metadata={'via': 'switch-tenant'},
            )
        else:
            if not user.organization_id:
                return Response(
                    {'success': False, 'error': {'code': 'FORBIDDEN', 'message': 'User has no active organization'}},
                    status=status.HTTP_403_FORBIDDEN
                )
            org = (
                Organization.objects.filter(id=user.organization_id, is_active=True)
                .filter(**lookup)
                .first()
            )
            if not org:
                emit_audit_event(
                    action='CROSS_TENANT_ACCESS_DENIED',
                    actor=user,
                    organization=user.organization,
                    resource_type='Organization',
                    resource_id=str(tenant_id),
                    metadata={'via': 'switch-tenant'},
                )
                return Response(
                    {'success': False, 'error': {'code': 'FORBIDDEN', 'message': 'Cross-tenant access denied'}},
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
        return Response({
            'success': True,
            'active_tenant': active_tenant,
            'message': f"Switched active tenant to {active_tenant['name']}"
        })


class SwitchPropertyView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        property_id = request.data.get('property_id')
        if not property_id:
            return Response(
                {'success': False, 'error': {'code': 'MISSING_FIELD', 'message': 'property_id is required'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        import uuid
        from apps.properties.models import Property
        user = request.user
        org = resolve_effective_organization(user)
        if not org:
            return Response(
                {'success': False, 'error': {'code': 'NO_ORGANIZATION', 'message': 'Active organization required'}},
                status=status.HTTP_403_FORBIDDEN
            )

        try:
            lookup = {'id': uuid.UUID(str(property_id))}
        except (ValueError, TypeError):
            lookup = {'code__iexact': str(property_id).strip()}

        prop = Property.all_objects.filter(organization=org, is_active=True, **lookup).first()
        if not prop or not user_has_property_access(user, prop):
            emit_audit_event(
                action='CROSS_PROPERTY_ACCESS_DENIED',
                actor=user,
                organization=org,
                resource_type='Property',
                resource_id=str(property_id),
                metadata={'via': 'switch-property'},
            )
            return Response(
                {'success': False, 'error': {'code': 'FORBIDDEN', 'message': 'Property not found or access denied'}},
                status=status.HTTP_403_FORBIDDEN
            )

        emit_audit_event(
            action='PROPERTY_SWITCH',
            actor=user,
            organization=org,
            resource_type='Property',
            resource_id=str(prop.id),
            metadata={'property_code': prop.code},
        )
        return Response({
            'success': True,
            'active_property': {
                'id': str(prop.id),
                'name': prop.name,
                'code': prop.code,
                'organization_id': str(prop.organization_id),
            },
            'message': f"Switched active property to {prop.name}",
        })


class HealthCheckView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        from django.db import connection
        from datetime import datetime, timezone
        db_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:
            db_ok = False

        http_status = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return Response(
            {
                'success': db_ok,
                'status': 'healthy' if db_ok else 'degraded',
                'database': 'operational' if db_ok else 'unreachable',
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'service': 'OmniHospitalManagement Backend API',
                'version': '1.0.0',
            },
            status=http_status,
        )


class ReadinessCheckView(APIView):
    """Deep readiness probe verifying database connectivity, cache backend, and channel layer."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        import uuid as uuid_lib
        from datetime import datetime, timezone
        from django.core.cache import cache
        from django.db import connection

        db_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:
            db_ok = False

        cache_ok = True
        probe_key = f"hmos:ready:{uuid_lib.uuid4().hex}"
        try:
            cache.set(probe_key, "ok", timeout=10)
            cache_ok = cache.get(probe_key) == "ok"
            cache.delete(probe_key)
        except Exception:
            cache_ok = False

        channels_ok = True
        try:
            from channels.layers import get_channel_layer
            channels_ok = get_channel_layer() is not None
        except Exception:
            channels_ok = False

        ready = db_ok and cache_ok and channels_ok
        http_status = status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE
        return Response(
            {
                'success': ready,
                'status': 'ready' if ready else 'not_ready',
                'checks': {
                    'database': 'operational' if db_ok else 'unreachable',
                    'cache': 'operational' if cache_ok else 'unavailable',
                    'channels': 'configured' if channels_ok else 'unavailable',
                },
                'timestamp': datetime.now(timezone.utc).isoformat(),
            },
            status=http_status,
        )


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

    @extend_schema(
        parameters=[OpenApiParameter('id', OpenApiTypes.STR, OpenApiParameter.PATH, description="Organization UUID or 'current'")]
    )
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
            if not user.organization_id or str(user.organization_id) != str(pk):
                org = None
            else:
                org = Organization.objects.filter(id=user.organization_id).first()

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

        org = resolve_effective_organization(user)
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
        ctx_tenant = get_current_tenant()
        if user.is_superuser or getattr(user, 'role', '') == 'SUPER_ADMIN':
            qs = User.objects.all().select_related('organization').prefetch_related('assigned_properties')
            if ctx_tenant is not None:
                qs = qs.filter(organization=ctx_tenant)
            return qs.order_by('-date_joined')
        org = resolve_effective_organization(user)
        if org:
            return (
                User.objects.filter(organization=org)
                .exclude(is_superuser=True)
                .exclude(role='SUPER_ADMIN')
                .select_related('organization')
                .prefetch_related('assigned_properties')
                .order_by('-date_joined')
            )
        return User.objects.none()

    def _assert_can_manage_target(self, actor, target_user):
        if target_user.is_superuser or getattr(target_user, 'role', '') == 'SUPER_ADMIN':
            if not (actor.is_superuser or getattr(actor, 'role', '') == 'SUPER_ADMIN'):
                raise PermissionDenied("Only platform administrators can manage SUPER_ADMIN accounts.")

    def perform_create(self, serializer):
        from apps.organizations.services import SubscriptionEntitlementService

        user = self.request.user
        if user.is_superuser or getattr(user, 'role', '') == 'SUPER_ADMIN':
            org = serializer.validated_data.get('organization') or resolve_effective_organization(user)
            SubscriptionEntitlementService.assert_can_create_user(org)
            serializer.save(organization=org)
        else:
            org = resolve_effective_organization(user)
            SubscriptionEntitlementService.assert_can_create_user(org)
            serializer.save(organization=org)

    def perform_update(self, serializer):
        user = self.request.user
        self._assert_can_manage_target(user, serializer.instance)
        if user.is_superuser or getattr(user, 'role', '') == 'SUPER_ADMIN':
            serializer.save()
        else:
            org = resolve_effective_organization(user)
            serializer.save(organization=org)

    @action(detail=True, methods=['post'], url_path='toggle-active')
    def toggle_active(self, request, pk=None):
        target_user = self.get_object()
        self._assert_can_manage_target(request.user, target_user)
        if target_user.id == request.user.id and target_user.is_active:
            return Response(
                {'success': False, 'error': 'You cannot deactivate your own active account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=['is_active'])
        if not target_user.is_active:
            revoke_user_tokens(user=target_user, bump_version=True)
            emit_audit_event(
                action='USER_DEACTIVATED',
                actor=request.user,
                organization=getattr(target_user, 'organization', None),
                resource_type='User',
                resource_id=str(target_user.id),
            )
        else:
            emit_audit_event(
                action='USER_ACTIVATED',
                actor=request.user,
                organization=getattr(target_user, 'organization', None),
                resource_type='User',
                resource_id=str(target_user.id),
            )
        return Response({
            'success': True,
            'is_active': target_user.is_active,
            'message': f"User {target_user.email} is now {'Active' if target_user.is_active else 'Deactivated'}."
        })

    @action(detail=True, methods=['post'], url_path='activate')
    def activate(self, request, pk=None):
        target_user = self.get_object()
        self._assert_can_manage_target(request.user, target_user)
        target_user.is_active = True
        target_user.save(update_fields=['is_active'])
        emit_audit_event(
            action='USER_ACTIVATED',
            actor=request.user,
            organization=getattr(target_user, 'organization', None),
            resource_type='User',
            resource_id=str(target_user.id),
        )
        return Response({'success': True, 'is_active': True, 'message': f"User {target_user.email} activated."})

    @action(detail=True, methods=['post'], url_path='deactivate')
    def deactivate(self, request, pk=None):
        target_user = self.get_object()
        self._assert_can_manage_target(request.user, target_user)
        if target_user.id == request.user.id:
            return Response(
                {'success': False, 'error': 'You cannot deactivate your own active account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target_user.is_active = False
        target_user.save(update_fields=['is_active'])
        revoke_user_tokens(user=target_user, bump_version=True)
        emit_audit_event(
            action='USER_DEACTIVATED',
            actor=request.user,
            organization=getattr(target_user, 'organization', None),
            resource_type='User',
            resource_id=str(target_user.id),
        )
        return Response({'success': True, 'is_active': False, 'message': f"User {target_user.email} deactivated."})

    @action(detail=True, methods=['post'], url_path='toggle-status')
    def toggle_status(self, request, pk=None):
        return self.toggle_active(request, pk)

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        password = request.data.get('new_password') or request.data.get('password')
        if not password:
            return Response({'success': False, 'error': 'new_password is required.'}, status=status.HTTP_400_BAD_REQUEST)
        target_user = self.get_object()
        self._assert_can_manage_target(request.user, target_user)
        try:
            validate_password(password, target_user)
        except DjangoValidationError as exc:
            return Response(
                {'success': False, 'error': exc.messages[0] if exc.messages else 'Password does not meet complexity requirements.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target_user.set_password(password)
        target_user.save(update_fields=['password'])
        revoke_user_tokens(user=target_user, bump_version=True)
        emit_audit_event(
            action='ADMIN_PASSWORD_RESET',
            actor=request.user,
            organization=getattr(target_user, 'organization', None),
            resource_type='User',
            resource_id=str(target_user.id),
        )
        return Response({
            'success': True,
            'message': f"Password for {target_user.email} has been updated and active sessions revoked."
        })


class UserRoleAssignmentViewSet(viewsets.ModelViewSet):
    """Manage backward-compatible property- and department-scoped role assignments."""
    serializer_class = UserRoleAssignmentSerializer
    permission_classes = [IsOrganizationAdmin]
    filterset_fields = ['user', 'property', 'department', 'role', 'is_active']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return UserRoleAssignment.objects.none()
        org = resolve_effective_organization(user)
        if not org:
            return UserRoleAssignment.objects.none()
        return UserRoleAssignment.objects.filter(organization=org).select_related('user', 'property', 'organization')

    def perform_create(self, serializer):
        org = resolve_effective_organization(self.request.user)
        if not org:
            raise PermissionDenied("Active organization context is required.")
        assignment = serializer.save(organization=org)
        emit_audit_event(
            action='SCOPED_ROLE_ASSIGNED',
            actor=self.request.user,
            organization=org,
            resource_type='UserRoleAssignment',
            resource_id=str(assignment.id),
            metadata={'target_user_id': str(assignment.user_id), 'role': assignment.role, 'department': assignment.department},
        )
