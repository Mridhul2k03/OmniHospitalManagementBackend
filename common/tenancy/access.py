"""
Authoritative organization-level and property-level authorization & FK validation helpers.
"""
from typing import List, Optional
from rest_framework.exceptions import PermissionDenied
from common.context import get_current_tenant, get_current_property

ORG_WIDE_ROLES = frozenset({
    'SUPER_ADMIN',
    'ORG_ADMIN',
})


def resolve_effective_organization(user):
    """
    Resolve the active organization for `user`.
    - Active thread/request tenant context takes precedence when present (already validated).
    - Regular users fall back to `user.organization` (if active).
    - SuperAdmins without an active tenant context or `user.organization` return None (fail closed).
    """
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'is_active', True):
        return None

    ctx_tenant = get_current_tenant()
    user_org = getattr(user, 'organization', None)
    is_platform_admin = getattr(user, 'is_superuser', False) or getattr(user, 'role', '') == 'SUPER_ADMIN'

    if ctx_tenant is not None:
        if is_platform_admin:
            return ctx_tenant if getattr(ctx_tenant, 'is_active', True) else None
        if user_org and ctx_tenant.id == user_org.id and getattr(user_org, 'is_active', True):
            return user_org
        return None

    if user_org and getattr(user_org, 'is_active', True):
        return user_org
    return None


def get_authorized_property_ids(
    user,
    organization=None,
    ignore_active_property: bool = False,
) -> Optional[List]:
    """
    Determine property UUIDs the user is authorized to access within `organization`.

    Returns:
      - `None` if user is unrestricted across the whole organization (and no X-Property-ID narrowing is active).
      - A list of allowed property UUIDs when restricted by `user.assigned_properties` or `X-Property-ID`.
      - `[]` (empty list) if user is unauthorized / has no valid organization.
    """
    org = organization or resolve_effective_organization(user)
    if not org:
        return []

    is_platform_admin = getattr(user, 'is_superuser', False) or getattr(user, 'role', '') == 'SUPER_ADMIN'
    is_org_admin = getattr(user, 'role', '') in ORG_WIDE_ROLES

    active_prop = None if ignore_active_property else get_current_property()
    if active_prop is not None:
        if getattr(active_prop, 'organization_id', None) != org.id:
            return []
        if not is_platform_admin and not is_org_admin and hasattr(user, 'assigned_properties'):
            assigned_ids = list(
                user.assigned_properties.filter(organization=org, is_active=True).values_list('id', flat=True)
            )
            if assigned_ids and active_prop.id not in assigned_ids:
                return []
        return [active_prop.id]

    if is_platform_admin or is_org_admin:
        return None

    if hasattr(user, 'assigned_properties'):
        assigned_ids = list(
            user.assigned_properties.filter(organization=org, is_active=True).values_list('id', flat=True)
        )
        if assigned_ids:
            return assigned_ids

    return None


def user_has_property_access(user, prop) -> bool:
    """Return True iff `user` is authorized to access `prop` within its active organization."""
    if not prop:
        return False
    org = resolve_effective_organization(user)
    if not org or getattr(prop, 'organization_id', None) != org.id:
        return False
    if not getattr(prop, 'is_active', True):
        return False

    is_platform_admin = getattr(user, 'is_superuser', False) or getattr(user, 'role', '') == 'SUPER_ADMIN'
    is_org_admin = getattr(user, 'role', '') in ORG_WIDE_ROLES
    if is_platform_admin or is_org_admin:
        return True

    if hasattr(user, 'assigned_properties'):
        assigned_ids = list(
            user.assigned_properties.filter(organization=org, is_active=True).values_list('id', flat=True)
        )
        if assigned_ids:
            return prop.id in assigned_ids

    return True


def filter_queryset_by_property_scope(queryset, user, property_field: str = 'property'):
    """Scope a queryset by active organization and authorized property IDs."""
    org = resolve_effective_organization(user)
    if not org:
        return queryset.none()

    # Always enforce organization boundary first
    if hasattr(queryset.model, 'organization_id'):
        queryset = queryset.filter(organization=org)
    elif property_field in ('', 'self', 'id'):
        queryset = queryset.filter(organization=org)
    else:
        queryset = queryset.filter(**{f"{property_field}__organization": org})

    allowed_ids = get_authorized_property_ids(user, org)
    if allowed_ids is None:
        return queryset
    if not allowed_ids:
        return queryset.none()

    lookup_key = "id__in" if property_field in ('', 'self', 'id') else f"{property_field}_id__in"
    return queryset.filter(**{lookup_key: allowed_ids})


def validate_tenant_and_property_access(user, obj, label: str = "Resource"):
    """
    Validate that an existing model instance belongs to the user's active organization
    and authorized property scope. Raises PermissionDenied on violation.
    """
    org = resolve_effective_organization(user)
    if not org:
        raise PermissionDenied("Active organization context is required.")

    obj_org_id = getattr(obj, 'organization_id', None)
    if obj_org_id is None and hasattr(obj, 'property') and obj.property is not None:
        obj_org_id = obj.property.organization_id
    if obj_org_id is None and hasattr(obj, 'building') and obj.building is not None:
        obj_org_id = obj.building.property.organization_id
    if obj_org_id is None and hasattr(obj, 'rate_plan') and obj.rate_plan is not None:
        obj_org_id = obj.rate_plan.property.organization_id

    if obj_org_id != org.id:
        raise PermissionDenied(f"{label} does not belong to your organization.")

    prop = None
    if hasattr(obj, 'property') and obj.property is not None:
        prop = obj.property
    elif hasattr(obj, 'building') and obj.building is not None:
        prop = obj.building.property
    elif hasattr(obj, 'rate_plan') and obj.rate_plan is not None:
        prop = obj.rate_plan.property
    elif obj.__class__.__name__ == 'Property':
        prop = obj

    if prop is not None and not user_has_property_access(user, prop):
        raise PermissionDenied(f"You are not authorized to access {label} for this property.")
