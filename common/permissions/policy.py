"""
Centralized Enterprise RBAC Policy Engine (Segment 06).

Evaluates platform, organization, property, department, resource, and action-level
permissions with default-deny semantics across all 20 HMOS roles plus backward-compatible
scoped role assignments (`UserRoleAssignment`).
"""
from dataclasses import dataclass
from typing import Dict, FrozenSet, Iterable, List, Optional, Set
from rest_framework.exceptions import PermissionDenied
from common.tenancy.access import (
    resolve_effective_organization,
    user_has_property_access,
    validate_tenant_and_property_access,
)

ALL_ROLES: FrozenSet[str] = frozenset({
    'SUPER_ADMIN',
    'ORG_ADMIN',
    'CEO',
    'PRESIDENT',
    'VICE_PRESIDENT',
    'OPERATIONS_DIRECTOR',
    'PROPERTY_MANAGER',
    'FRONT_DESK',
    'HOUSEKEEPING',
    'RESTAURANT_POS',
    'CHEF_KITCHEN',
    'MAINTENANCE',
    'ACCOUNTANT',
    'HR',
    'SECURITY_STAFF',
    'TRANSPORT_DISPATCHER',
    'DRIVER',
    'TRANSPORT_VENDOR',
    'SHAREHOLDER',
    'GUEST',
})

EXECUTIVE_ROLES: FrozenSet[str] = frozenset({
    'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT', 'OPERATIONS_DIRECTOR',
})

MANAGEMENT_ROLES: FrozenSet[str] = frozenset({
    'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
    'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
})

ALL_PROPERTY_STAFF_ROLES: FrozenSet[str] = frozenset({
    'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT', 'OPERATIONS_DIRECTOR',
    'PROPERTY_MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'RESTAURANT_POS',
    'CHEF_KITCHEN', 'MAINTENANCE', 'ACCOUNTANT', 'HR', 'SECURITY_STAFF',
    'TRANSPORT_DISPATCHER', 'DRIVER',
})


@dataclass(frozen=True)
class ResourcePolicy:
    """Defines read/write role entitlements and authorization scope for a resource."""
    scope: str  # 'platform' | 'organization' | 'property' | 'department' | 'self'
    department: str
    read_roles: FrozenSet[str]
    write_roles: FrozenSet[str]
    actions: Dict[str, FrozenSet[str]] = None


# Authoritative default-deny Resource -> Action Policy Matrix
RESOURCE_POLICIES: Dict[str, ResourcePolicy] = {
    'platform': ResourcePolicy(
        scope='platform',
        department='platform',
        read_roles=frozenset({'SUPER_ADMIN'}),
        write_roles=frozenset({'SUPER_ADMIN'}),
    ),
    'organizations': ResourcePolicy(
        scope='organization',
        department='corporate',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN'}),
    ),
    'users': ResourcePolicy(
        scope='organization',
        department='hr',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN'}),
    ),
    'properties': ResourcePolicy(
        scope='property',
        department='properties',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK',
            'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT', 'HR', 'SECURITY_STAFF',
            'TRANSPORT_DISPATCHER', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER'}),
    ),
    'rooms': ResourcePolicy(
        scope='property',
        department='frontoffice',
        read_roles=ALL_PROPERTY_STAFF_ROLES | frozenset({'SUPER_ADMIN', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'HOUSEKEEPING'}),
        actions={
            'transfer': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
            'status_transition': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE'}),
        },
    ),
    'reservations': ResourcePolicy(
        scope='property',
        department='frontoffice',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK',
            'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
    ),
    'frontoffice': ResourcePolicy(
        scope='property',
        department='frontoffice',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK',
            'HOUSEKEEPING', 'ACCOUNTANT', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
    ),
    'guests': ResourcePolicy(
        scope='property',
        department='frontoffice',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'ACCOUNTANT'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
    ),
    'billing': ResourcePolicy(
        scope='property',
        department='billing',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK',
            'ACCOUNTANT', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'ACCOUNTANT'}),
        actions={
            'void_charge': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'ACCOUNTANT'}),
            'void_charge_nested': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'ACCOUNTANT'}),
            'night_audit': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'ACCOUNTANT', 'FRONT_DESK'}),
        },
    ),
    'payments': ResourcePolicy(
        scope='property',
        department='billing',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK',
            'ACCOUNTANT', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'ACCOUNTANT'}),
        actions={
            'refund': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'ACCOUNTANT'}),
        },
    ),
    'pricing': ResourcePolicy(
        scope='property',
        department='revenue',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK',
            'ACCOUNTANT', 'SHAREHOLDER',
        }),
        write_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
        }),
    ),
    'loyalty': ResourcePolicy(
        scope='organization',
        department='marketing',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
    ),
    'corporate': ResourcePolicy(
        scope='organization',
        department='corporate',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'ACCOUNTANT', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'OPERATIONS_DIRECTOR'}),
    ),
    'shareholder': ResourcePolicy(
        scope='organization',
        department='shareholder',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'VICE_PRESIDENT',
            'OPERATIONS_DIRECTOR', 'ACCOUNTANT', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN'}),
    ),
    'dining': ResourcePolicy(
        scope='department',
        department='dining',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'RESTAURANT_POS', 'CHEF_KITCHEN', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'RESTAURANT_POS', 'FRONT_DESK'}),
    ),
    'kitchen': ResourcePolicy(
        scope='department',
        department='kitchen',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'RESTAURANT_POS', 'CHEF_KITCHEN', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'RESTAURANT_POS', 'CHEF_KITCHEN', 'FRONT_DESK'}),
    ),
    'housekeeping': ResourcePolicy(
        scope='department',
        department='housekeeping',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'HOUSEKEEPING', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'HOUSEKEEPING', 'FRONT_DESK'}),
        actions={
            'assign': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
            'claim_lost_found': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'SECURITY_STAFF'}),
        },
    ),
    'maintenance': ResourcePolicy(
        scope='department',
        department='maintenance',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'MAINTENANCE', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'MAINTENANCE', 'FRONT_DESK'}),
        actions={
            'assign': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
            'verify': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
        },
    ),
    'security': ResourcePolicy(
        scope='department',
        department='security',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'SECURITY_STAFF', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'SECURITY_STAFF', 'FRONT_DESK'}),
    ),
    'cloakroom': ResourcePolicy(
        scope='department',
        department='security',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'SECURITY_STAFF', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'SECURITY_STAFF', 'FRONT_DESK'}),
    ),
    'transport': ResourcePolicy(
        scope='department',
        department='transport',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
            'TRANSPORT_DISPATCHER', 'DRIVER', 'TRANSPORT_VENDOR', 'FRONT_DESK', 'SHAREHOLDER',
        }),
        write_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
            'TRANSPORT_DISPATCHER', 'DRIVER', 'FRONT_DESK',
        }),
        actions={
            'dispatch': frozenset({
                'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
                'TRANSPORT_DISPATCHER', 'FRONT_DESK',
            }),
            'manage_fleet': frozenset({
                'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
                'TRANSPORT_DISPATCHER',
            }),
            'bill_folio': frozenset({
                'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
                'TRANSPORT_DISPATCHER', 'FRONT_DESK',
            }),
        },
    ),
    'spa': ResourcePolicy(
        scope='department',
        department='spa',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
    ),
    'inventory': ResourcePolicy(
        scope='department',
        department='inventory',
        read_roles=frozenset({
            'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
            'ACCOUNTANT', 'RESTAURANT_POS', 'CHEF_KITCHEN', 'HOUSEKEEPING', 'MAINTENANCE', 'SHAREHOLDER',
        }),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'ACCOUNTANT'}),
        actions={
            'consume': frozenset({
                'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER',
                'ACCOUNTANT', 'RESTAURANT_POS', 'CHEF_KITCHEN', 'HOUSEKEEPING', 'MAINTENANCE',
            }),
        },
    ),
    'events': ResourcePolicy(
        scope='department',
        department='events',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK'}),
    ),
    'channels': ResourcePolicy(
        scope='property',
        department='channels',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER'}),
    ),
    'hr': ResourcePolicy(
        scope='department',
        department='hr',
        read_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'HR', 'SHAREHOLDER'}),
        write_roles=frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'HR'}),
        actions={
            'report': frozenset({'SUPER_ADMIN', 'ORG_ADMIN', 'CEO', 'PRESIDENT', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'HR'}),
        },
    ),
    'guest_self': ResourcePolicy(
        scope='self',
        department='self',
        read_roles=ALL_ROLES,
        write_roles=frozenset({'GUEST', 'SUPER_ADMIN', 'ORG_ADMIN', 'FRONT_DESK', 'PROPERTY_MANAGER'}),
    ),
}


def resolve_user_roles(user, organization=None, property_obj=None, department: Optional[str] = None) -> Set[str]:
    """
    Resolve all effective roles for `user` by combining primary `user.role`
    with any active backward-compatible scoped `UserRoleAssignment` entries.
    """
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'is_active', True):
        return set()

    roles: Set[str] = set()
    if getattr(user, 'is_superuser', False):
        roles.add('SUPER_ADMIN')
    primary_role = getattr(user, 'role', '')
    if primary_role:
        roles.add(primary_role)

    # Layer optional scoped multi-property / multi-department role assignments
    org = organization or resolve_effective_organization(user)
    if org and hasattr(user, 'role_assignments'):
        qs = user.role_assignments.filter(organization=org, is_active=True)
        if property_obj is not None:
            from django.db.models import Q
            qs = qs.filter(Q(property=property_obj) | Q(property__isnull=True))
        if department:
            from django.db.models import Q
            qs = qs.filter(Q(department=department) | Q(department=''))
        for r in qs.values_list('role', flat=True):
            roles.add(r)

    return roles


def evaluate_policy(
    user,
    resource: str,
    method: str = 'GET',
    action_name: Optional[str] = None,
    obj=None,
) -> bool:
    """
    Centralized default-deny policy evaluator.
    Checks authentication, active account, strict Shareholder read-only perimeter,
    organization/property isolation (when object is supplied), and role entitlement.
    """
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'is_active', True):
        return False

    policy = RESOURCE_POLICIES.get(resource)
    if policy is None:
        return False

    is_safe = method in ('GET', 'HEAD', 'OPTIONS')
    roles = resolve_user_roles(user, department=policy.department)

    # Strict Shareholder read-only invariant regardless of endpoint
    if 'SHAREHOLDER' in roles and len(roles) == 1 and not is_safe:
        return False

    # Guest role strictly restricted to self-scoped endpoints
    if roles == {'GUEST'} and policy.scope != 'self':
        return False

    is_platform_admin = getattr(user, 'is_superuser', False) or 'SUPER_ADMIN' in roles
    if is_platform_admin:
        allowed_by_role = True
    else:
        allowed_set = policy.read_roles if is_safe else policy.write_roles
        if action_name and policy.actions and action_name in policy.actions:
            allowed_set = policy.actions[action_name]
        allowed_by_role = bool(roles & allowed_set)

    if not allowed_by_role:
        return False

    # Enforce active subscription and configurable module entitlements
    if not is_platform_admin and policy.scope not in ('platform', 'self') and resource not in ('organizations', 'users'):
        org = resolve_effective_organization(user)
        if not org:
            return False
        from apps.organizations.services import SubscriptionEntitlementService
        if not SubscriptionEntitlementService.is_module_enabled(org, resource):
            return False

    if obj is None:
        return True

    # Platform-scoped objects exempt from org filter only for SuperAdmin
    if policy.scope == 'platform':
        return 'SUPER_ADMIN' in roles

    # Self-scoped guest objects verify direct ownership for GUEST role
    if policy.scope == 'self' and roles == {'GUEST'}:
        obj_user_id = getattr(obj, 'user_id', None) or getattr(obj, 'id', None)
        obj_email = getattr(obj, 'email', None) or getattr(getattr(obj, 'guest', None), 'email', None)
        if obj_user_id == user.id or (obj_email and obj_email.lower() == user.email.lower()):
            return True
        return False

    # Enforce strict organization & property boundaries on target object
    try:
        validate_tenant_and_property_access(user, obj, label=resource.title())
    except PermissionDenied:
        return False

    # If property context applies, re-evaluate property-scoped UserRoleAssignment if needed
    prop = None
    if hasattr(obj, 'property') and obj.property is not None:
        prop = obj.property
    elif obj.__class__.__name__ == 'Property':
        prop = obj
    if prop is not None and not user_has_property_access(user, prop):
        return False

    return True


def build_resource_matrix(user, organization=None) -> Dict[str, Dict[str, object]]:
    """Build full {resource: {read, write, create, update, delete, actions}} permission map."""
    matrix: Dict[str, Dict[str, object]] = {}
    for res_name, policy in RESOURCE_POLICIES.items():
        can_read = evaluate_policy(user, res_name, method='GET')
        can_write = evaluate_policy(user, res_name, method='POST')
        action_flags = {}
        if policy.actions:
            for act_name in policy.actions:
                action_flags[act_name] = evaluate_policy(
                    user, res_name, method='POST', action_name=act_name
                )
        matrix[res_name] = {
            'scope': policy.scope,
            'department': policy.department,
            'read': can_read,
            'create': can_write,
            'update': can_write,
            'delete': can_write,
            'actions': action_flags,
        }
    return matrix
