"""
Tenant-aware and property-aware cache key isolation helpers.
Prevents cross-tenant cache key collisions by mandating explicit tenant scoping.
"""
from typing import Any, Optional
from django.core.cache import cache
from common.context import get_current_tenant


def tenant_cache_key(key: str, organization=None, property_obj=None) -> str:
    """Build a strictly namespaced cache key for a tenant (and optional property)."""
    org = organization or get_current_tenant()
    org_id = getattr(org, 'id', org) if org else None
    if not org_id:
        raise ValueError("Tenant context or organization is required to build a tenant cache key.")
    prop_id = getattr(property_obj, 'id', property_obj) if property_obj else None
    if prop_id:
        return f"tenant:{org_id}:prop:{prop_id}:{key}"
    return f"tenant:{org_id}:{key}"


def tenant_cache_get(key: str, default: Any = None, organization=None, property_obj=None) -> Any:
    return cache.get(tenant_cache_key(key, organization=organization, property_obj=property_obj), default)


def tenant_cache_set(key: str, value: Any, timeout: Optional[int] = 300, organization=None, property_obj=None) -> None:
    cache.set(tenant_cache_key(key, organization=organization, property_obj=property_obj), value, timeout=timeout)


def tenant_cache_delete(key: str, organization=None, property_obj=None) -> None:
    cache.delete(tenant_cache_key(key, organization=organization, property_obj=property_obj))
