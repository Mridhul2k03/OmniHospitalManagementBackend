"""
Accounts serializers supporting JWT token generation and user profiles.
"""
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from .capabilities import get_user_context_capabilities
from .models import User, UserRoleAssignment


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # Custom claims embedded in JWT
        token['email'] = user.email
        token['username'] = user.username
        token['full_name'] = user.full_name
        token['role'] = user.role
        token['organization_id'] = str(user.organization_id) if user.organization_id else None
        token['is_superuser'] = user.is_superuser
        token['token_version'] = getattr(user, 'token_version', 1)
        return token

    def validate(self, attrs):
        data = super().validate(attrs)

        # Include detailed user context in the direct login response
        org = self.user.organization

        # SECURITY: Fail closed if no active organization
        if not org or not getattr(org, 'is_active', True):
            raise serializers.ValidationError("User organization is missing or inactive. Contact platform administrator.")

        from apps.properties.models import Property
        from common.tenancy.access import get_authorized_property_ids

        caps = get_user_context_capabilities(self.user, org)
        props_qs = Property.all_objects.filter(organization=org, is_active=True).order_by('name')
        allowed_prop_ids = get_authorized_property_ids(self.user, org, ignore_active_property=True)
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

        active_tenant = {
            'id': str(org.id),
            'name': org.name,
            'slug': org.code.lower() if org.code else '',
            'code': org.code if org.code else '',
            'institution_type': 'luxury_hospitality_chain',
            'subscription_tier': org.subscription_tier.lower() if org.subscription_tier else 'enterprise',
            'is_default': True,
        }
        data['user'] = {
            'id': str(self.user.id),
            'email': self.user.email,
            'username': self.user.username,
            'first_name': self.user.first_name,
            'last_name': self.user.last_name,
            'full_name': self.user.full_name,
            'role': self.user.role,
            'roles': caps['roles'],
            'organization_id': str(self.user.organization_id),
            'organization_name': self.user.organization.name,
            'assigned_property_ids': [str(pid) for pid in self.user.assigned_properties.values_list('id', flat=True)],
            'is_superuser': self.user.is_superuser,
            'is_staff': self.user.is_staff,
            'is_email_verified': self.user.is_email_verified,
            'is_phone_verified': self.user.is_phone_verified,
        }
        data['organization'] = active_tenant
        data['active_tenant'] = active_tenant
        data['accessible_tenants'] = [active_tenant]
        data['accessible_properties'] = accessible_properties
        data['roles'] = caps['roles']
        data['scoped_roles'] = caps['scoped_roles']
        data['permissions'] = caps['permissions']
        data['resource_matrix'] = caps['resource_matrix']
        data['enabled_modules'] = caps['enabled_modules']
        data['allowed_routes'] = caps['allowed_routes']
        data['scopes'] = caps['scopes']
        return data


class CustomTokenRefreshSerializer(TokenRefreshSerializer):
    """Validates active user, active org, and current `token_version` during refresh rotation."""

    def validate(self, attrs):
        incoming_refresh = RefreshToken(attrs['refresh'])
        user_id = incoming_refresh.get('user_id')
        user = User.objects.select_related('organization').filter(id=user_id).first()
        if not user or not user.is_active:
            raise InvalidToken("User account is inactive or no longer exists.")

        tok_version = incoming_refresh.get('token_version')
        if tok_version is not None and int(tok_version) != int(getattr(user, 'token_version', 1)):
            raise InvalidToken("Refresh token has been revoked.")

        if user.organization and not user.organization.is_active:
            raise InvalidToken("User organization is inactive.")

        return super().validate(attrs)


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    organization_name = serializers.CharField(source='organization.name', read_only=True)

    class Meta:
        model = User
        fields = (
            'id', 'email', 'username', 'first_name', 'last_name',
            'full_name', 'role', 'organization', 'organization_name',
            'assigned_properties',
            'phone_number', 'is_email_verified', 'is_phone_verified',
            'is_2fa_enabled', 'is_active', 'is_staff',
            'is_superuser', 'date_joined', 'password'
        )
        read_only_fields = ('id', 'full_name', 'date_joined', 'is_superuser', 'is_email_verified', 'is_phone_verified')
        extra_kwargs = {
            'username': {'required': False, 'allow_blank': True},
            'password': {'write_only': True, 'required': False},
            'assigned_properties': {'required': False},
        }

    def validate(self, attrs):
        request = self.context.get('request')
        actor = getattr(request, 'user', None)
        is_platform_admin = bool(
            actor and actor.is_authenticated and (
                getattr(actor, 'is_superuser', False) or getattr(actor, 'role', '') == 'SUPER_ADMIN'
            )
        )

        # Determine effective organization for the target user
        target_org = attrs.get('organization')
        if target_org is None and self.instance is not None:
            target_org = self.instance.organization
        if target_org is None and actor is not None and getattr(actor, 'is_authenticated', False):
            from common.tenancy.access import resolve_effective_organization
            target_org = resolve_effective_organization(actor)

        if actor is not None and getattr(actor, 'is_authenticated', False) and not is_platform_admin:
            from common.tenancy.access import resolve_effective_organization
            actor_org = resolve_effective_organization(actor)
            if 'organization' in attrs and attrs['organization'] != actor_org:
                raise serializers.ValidationError({
                    'organization': 'Cannot assign a user to a different organization.'
                })
            if attrs.get('role') == 'SUPER_ADMIN':
                raise serializers.ValidationError({
                    'role': 'Only platform administrators can assign the SUPER_ADMIN role.'
                })
            if not target_org:
                target_org = actor_org

        assigned_props = attrs.get('assigned_properties')
        if assigned_props is not None:
            if not target_org:
                raise serializers.ValidationError({
                    'assigned_properties': 'An organization is required before assigning properties.'
                })
            invalid_props = [p for p in assigned_props if p.organization_id != target_org.id]
            if invalid_props:
                raise serializers.ValidationError({
                    'assigned_properties': 'All assigned properties must belong to the user\'s organization.'
                })
        return attrs

    def create(self, validated_data):
        import uuid

        password = validated_data.pop('password', None)
        assigned_properties = validated_data.pop('assigned_properties', None)
        if validated_data.get('email'):
            validated_data['email'] = validated_data['email'].strip().lower()
        raw_username = (validated_data.get('username') or '').strip()
        if not raw_username:
            email = validated_data.get('email') or ''
            base_username = (email.split('@')[0] if '@' in email else 'user').strip() or 'user'
            base_username = base_username[:140]
            candidate = base_username
            while User.objects.filter(username=candidate).exists():
                candidate = f"{base_username[:140]}_{uuid.uuid4().hex[:4]}"
            validated_data['username'] = candidate
        else:
            validated_data['username'] = raw_username

        user = User(**validated_data)
        if password:
            validate_password(password, user)
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        if assigned_properties is not None:
            user.assigned_properties.set(assigned_properties)
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        assigned_properties = validated_data.pop('assigned_properties', None)
        if 'username' in validated_data and not (validated_data['username'] or '').strip():
            validated_data.pop('username')
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            validate_password(password, instance)
            instance.set_password(password)
        instance.save()
        if assigned_properties is not None:
            instance.assigned_properties.set(assigned_properties)
        return instance


class SendOTPSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=['email', 'phone'], required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    purpose = serializers.ChoiceField(choices=['register', 'password_reset'], default='register', required=False)


class VerifyOTPSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=['email', 'phone'], required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    otp = serializers.CharField(required=False, allow_blank=True)
    code = serializers.CharField(required=False, allow_blank=True)
    purpose = serializers.ChoiceField(choices=['register', 'password_reset'], default='register', required=False)


class PasswordResetRequestSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=['email', 'phone'], required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)


class PasswordResetConfirmSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=['email', 'phone'], required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    otp = serializers.CharField(required=False, allow_blank=True)
    otp_code = serializers.CharField(required=False, allow_blank=True)
    verification_token = serializers.CharField(required=False, allow_blank=True)
    new_password = serializers.CharField(write_only=True, min_length=8)


class UserRoleAssignmentSerializer(serializers.ModelSerializer):
    property_code = serializers.CharField(source='property.code', read_only=True)
    user_email = serializers.CharField(source='user.email', read_only=True)

    class Meta:
        model = UserRoleAssignment
        fields = (
            'id', 'user', 'user_email', 'organization',
            'property', 'property_code', 'department',
            'role', 'is_active', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')

    def validate(self, attrs):
        request = self.context.get('request')
        actor = getattr(request, 'user', None)
        is_platform_admin = bool(
            actor and actor.is_authenticated and (
                getattr(actor, 'is_superuser', False) or getattr(actor, 'role', '') == 'SUPER_ADMIN'
            )
        )

        if not is_platform_admin and attrs.get('role') == 'SUPER_ADMIN':
            raise serializers.ValidationError({'role': 'Only platform administrators can assign SUPER_ADMIN.'})

        from common.tenancy.access import resolve_effective_organization
        org = resolve_effective_organization(actor) if actor else None
        if not org:
            raise serializers.ValidationError({'organization': 'Active organization context is required.'})

        target_user = attrs.get('user') or getattr(self.instance, 'user', None)
        if target_user and target_user.organization_id and target_user.organization_id != org.id:
            raise serializers.ValidationError({'user': 'Target user belongs to a different organization.'})

        prop = attrs.get('property')
        if prop is not None and prop.organization_id != org.id:
            raise serializers.ValidationError({'property': 'Property must belong to the active organization.'})

        return attrs
