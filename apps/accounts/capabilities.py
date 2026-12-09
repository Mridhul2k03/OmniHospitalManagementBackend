"""
Unified frontend/backend capability & effective permission resolver powered by
`common.permissions.policy` (single source of truth).
"""
from typing import Any, Dict, List
from common.permissions.policy import (
    RESOURCE_POLICIES,
    build_resource_matrix,
    resolve_user_roles,
)
from common.tenancy.access import get_authorized_property_ids

ALL_MODULES = [
    'pms',
    'frontoffice',
    'rooms',
    'reservations',
    'availability',
    'guests',
    'billing',
    'payments',
    'housekeeping',
    'maintenance',
    'dining',
    'kot',
    'inventory',
    'transport',
    'spa',
    'security',
    'cloakroom',
    'events',
    'pricing',
    'loyalty',
    'channels',
    'hr',
    'corporate',
    'shareholder',
]

TIER_MODULES: Dict[str, List[str]] = {
    'STARTER': [
        'pms', 'frontoffice', 'rooms', 'reservations', 'availability',
        'guests', 'billing', 'payments', 'housekeeping', 'maintenance',
    ],
    'PROFESSIONAL': [
        'pms', 'frontoffice', 'rooms', 'reservations', 'availability',
        'guests', 'billing', 'payments', 'housekeeping', 'maintenance',
        'dining', 'kot', 'inventory', 'transport', 'spa', 'security',
        'cloakroom', 'loyalty', 'channels',
    ],
    'ENTERPRISE': ALL_MODULES,
}

RESOURCE_TO_ROUTES: Dict[str, List[str]] = {
    'platform': ['/platform'],
    'organizations': ['/organization'],
    'users': ['/settings/users'],
    'properties': ['/properties'],
    'rooms': ['/rooms', '/rates'],
    'reservations': ['/reservations', '/availability'],
    'frontoffice': ['/front-office', '/check-in'],
    'guests': ['/guests'],
    'billing': ['/folios', '/billing'],
    'payments': ['/payments'],
    'pricing': ['/pricing'],
    'loyalty': ['/loyalty'],
    'corporate': ['/corporate', '/executive'],
    'shareholder': ['/shareholder'],
    'dining': ['/dining', '/kot'],
    'kitchen': ['/kitchen', '/kot'],
    'housekeeping': ['/housekeeping', '/lost-found'],
    'maintenance': ['/maintenance'],
    'security': ['/security', '/cloakroom'],
    'cloakroom': ['/cloakroom', '/security'],
    'transport': ['/transport'],
    'spa': ['/spa'],
    'inventory': ['/inventory'],
    'events': ['/events'],
    'channels': ['/channels'],
    'hr': ['/hr'],
    'guest_self': ['/guest-portal'],
}


def get_user_context_capabilities(user, organization=None) -> Dict[str, Any]:
    """
    Compute assigned roles, scoped role assignments, flat permission strings,
    structured resource_matrix, enabled modules, allowed frontend routes, and tenant scopes.
    """
    primary_role = getattr(user, 'role', 'GUEST') or 'GUEST'
    is_superuser = bool(getattr(user, 'is_superuser', False))

    effective_roles = resolve_user_roles(user, organization=organization)
    ordered_roles: List[str] = [primary_role] + sorted(r for r in effective_roles if r != primary_role)

    resource_matrix = build_resource_matrix(user, organization=organization)

    if is_superuser or 'SUPER_ADMIN' in effective_roles:
        permissions = ['*']
    else:
        perm_set: List[str] = []
        for res_name, flags in resource_matrix.items():
            if flags['read']:
                perm_set.append(f"{res_name}:view")
                perm_set.append(f"{res_name}:read")
            if flags['create']:
                perm_set.append(f"{res_name}:manage")
                perm_set.append(f"{res_name}:create")
                perm_set.append(f"{res_name}:update")
                perm_set.append(f"{res_name}:delete")
            for act_name, act_ok in flags.get('actions', {}).items():
                if act_ok:
                    perm_set.append(f"{res_name}:{act_name}")
        permissions = perm_set

    from apps.organizations.services import SubscriptionEntitlementService

    entitlements = SubscriptionEntitlementService.get_effective_entitlements(organization)
    tier = (entitlements.get('tier') or getattr(organization, 'subscription_tier', 'ENTERPRISE') or 'ENTERPRISE').upper()
    tier_modules = list(entitlements.get('enabled_modules') or TIER_MODULES.get(tier, ALL_MODULES))

    # Intersect configured subscription modules with resources the user can actually read
    readable_resources = {r for r, f in resource_matrix.items() if f['read']}
    module_resource_alias = {'pms': 'rooms', 'kot': 'dining', 'cloakroom': 'security', 'availability': 'reservations'}

    enabled_modules: List[str] = []
    for mod in tier_modules:
        res_key = module_resource_alias.get(mod, mod)
        if is_superuser or 'SUPER_ADMIN' in effective_roles or res_key in readable_resources:
            enabled_modules.append(mod)

    allowed_routes: List[str] = []
    for res_name in readable_resources:
        for route in RESOURCE_TO_ROUTES.get(res_name, []):
            if route not in allowed_routes:
                allowed_routes.append(route)

    scoped_roles = []
    if organization and hasattr(user, 'role_assignments'):
        for ra in user.role_assignments.filter(organization=organization, is_active=True).select_related('property'):
            scoped_roles.append({
                'id': str(ra.id),
                'role': ra.role,
                'property_id': str(ra.property_id) if ra.property_id else None,
                'property_code': ra.property.code if ra.property_id else None,
                'department': ra.department,
            })

    allowed_prop_ids = get_authorized_property_ids(user, organization, ignore_active_property=True) if organization else []
    departments = sorted({
        RESOURCE_POLICIES[r].department
        for r in readable_resources
        if r in RESOURCE_POLICIES
    })

    return {
        'roles': ordered_roles,
        'scoped_roles': scoped_roles,
        'permissions': permissions,
        'resource_matrix': resource_matrix,
        'enabled_modules': enabled_modules,
        'allowed_routes': allowed_routes,
        'scopes': {
            'platform': bool(is_superuser or 'SUPER_ADMIN' in effective_roles),
            'organization_id': str(organization.id) if organization else None,
            'property_ids': 'ALL' if allowed_prop_ids is None else [str(pid) for pid in allowed_prop_ids],
            'departments': departments,
        },
        'subscription': {
            'tier': entitlements.get('tier'),
            'status': entitlements.get('status'),
            'is_accessible': entitlements.get('is_accessible'),
            'max_properties': entitlements.get('max_properties'),
            'max_users': entitlements.get('max_users'),
            'max_rooms': entitlements.get('max_rooms'),
            'trial_ends_at': entitlements.get('trial_ends_at'),
            'expires_at': entitlements.get('expires_at'),
            'feature_flags': entitlements.get('feature_flags', {}),
        },
    }
