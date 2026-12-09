"""
Enterprise role-based & tenant-scoped permission classes.
All permission checks delegate to the centralized default-deny policy engine in `common.permissions.policy`.
"""
from rest_framework.permissions import BasePermission, SAFE_METHODS
from .policy import evaluate_policy


class ResourcePolicyPermission(BasePermission):
    """
    Centralized resource + action + object-level RBAC permission class.
    Subclasses or `HasResourcePermission(resource)` enforce default-deny policy checks
    on both `has_permission` and `has_object_permission`.
    """
    resource_name: str = ''

    def __init__(self, resource_name: str = ''):
        if resource_name:
            self.resource_name = resource_name

    def _resolve_resource(self, view) -> str:
        return self.resource_name or getattr(view, 'rbac_resource', '')

    def has_permission(self, request, view):
        resource = self._resolve_resource(view)
        if not resource:
            return False
        action_name = getattr(view, 'action', None)
        return evaluate_policy(
            request.user,
            resource=resource,
            method=request.method,
            action_name=action_name,
        )

    def has_object_permission(self, request, view, obj):
        resource = self._resolve_resource(view)
        if not resource:
            return False
        action_name = getattr(view, 'action', None)
        return evaluate_policy(
            request.user,
            resource=resource,
            method=request.method,
            action_name=action_name,
            obj=obj,
        )


def HasResourcePermission(resource_name: str):
    """Factory returning a DRF permission class bound to `resource_name`."""
    class _BoundResourcePermission(ResourcePolicyPermission):
        def __init__(self):
            super().__init__(resource_name=resource_name)

    _BoundResourcePermission.__name__ = f"Has{resource_name.title().replace('_', '')}Permission"
    return _BoundResourcePermission


class IsSuperAdmin(BasePermission):
    """Allows access strictly to platform superusers or users with role SUPER_ADMIN."""
    def has_permission(self, request, view):
        return evaluate_policy(request.user, 'platform', method=request.method)

    def has_object_permission(self, request, view, obj):
        return evaluate_policy(request.user, 'platform', method=request.method, obj=obj)


class IsOrganizationAdmin(BasePermission):
    """Allows access to superusers or organization administrators."""
    def has_permission(self, request, view):
        return evaluate_policy(request.user, 'users', method=request.method)

    def has_object_permission(self, request, view, obj):
        if not self.has_permission(request, view):
            return False
        if getattr(request.user, 'is_superuser', False) or getattr(request.user, 'role', '') == 'SUPER_ADMIN':
            return True
        from common.tenancy.access import resolve_effective_organization
        org = resolve_effective_organization(request.user)
        obj_org_id = getattr(obj, 'organization_id', None) or getattr(obj, 'id', None)
        return bool(org and obj_org_id == org.id)


class IsShareholderReadOnly(BasePermission):
    """
    Ensures shareholders have a strictly READ-ONLY perimeter.
    Any attempt by a shareholder to mutate data (POST, PUT, PATCH, DELETE) is rejected.
    """
    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated and getattr(request.user, 'is_active', True)):
            return False
        if getattr(request.user, 'role', '') == 'SHAREHOLDER':
            return request.method in SAFE_METHODS
        return True


class IsPropertyStaffOrAdmin(BasePermission):
    """Allows access to property staff members, corporate executives, or organization admins (not GUEST)."""
    def has_permission(self, request, view):
        return evaluate_policy(request.user, 'rooms', method=request.method)

    def has_object_permission(self, request, view, obj):
        return evaluate_policy(request.user, 'rooms', method=request.method, obj=obj)


class IsDiningStaff(ResourcePolicyPermission):
    resource_name = 'dining'


class IsKitchenStaff(ResourcePolicyPermission):
    resource_name = 'kitchen'


class IsHousekeepingStaff(ResourcePolicyPermission):
    resource_name = 'housekeeping'


class IsMaintenanceStaff(ResourcePolicyPermission):
    resource_name = 'maintenance'


class IsSecurityStaff(ResourcePolicyPermission):
    resource_name = 'security'


class IsCloakroomStaff(ResourcePolicyPermission):
    resource_name = 'cloakroom'


class IsTransportStaff(ResourcePolicyPermission):
    resource_name = 'transport'


class IsSpaStaff(ResourcePolicyPermission):
    resource_name = 'spa'


class IsGuestSelfOnly(ResourcePolicyPermission):
    resource_name = 'guest_self'
