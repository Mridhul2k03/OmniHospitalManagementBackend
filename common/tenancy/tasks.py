"""
Tenant-aware background task execution context.
Ensures Celery / async workers fail closed without an active organization and
cleanly restore & clear ContextVar tenant/property state.
"""
from contextlib import contextmanager
from functools import wraps

from apps.organizations.models import Organization
from apps.properties.models import Property
from common.auditing import emit_audit_event
from common.context import (
    clear_current_property,
    clear_current_tenant,
    set_current_property,
    set_current_tenant,
)


@contextmanager
def tenant_task_context(organization_id, property_id=None, task_name: str = ''):
    """
    Bind an explicit active Organization (and optional Property) to ContextVar for a background task.
    Fails closed if organization_id is missing, invalid, or inactive.
    """
    if not organization_id:
        raise ValueError("organization_id is required for tenant-scoped background tasks.")

    org = Organization.objects.filter(id=organization_id, is_active=True).first()
    if not org:
        raise PermissionError(f"Organization {organization_id} not found or inactive.")

    prop = None
    if property_id:
        prop = Property.all_objects.filter(id=property_id, organization=org, is_active=True).first()
        if not prop:
            raise PermissionError(f"Property {property_id} does not belong to organization {org.id} or is inactive.")

    set_current_tenant(org)
    if prop:
        set_current_property(prop)
    try:
        if task_name:
            emit_audit_event(
                action='TENANT_TASK_EXECUTION',
                resource_type='BackgroundTask',
                resource_id=task_name,
                organization=org,
                metadata={'property_id': str(prop.id) if prop else None},
            )
        yield org, prop
    finally:
        clear_current_property()
        clear_current_tenant()


def tenant_task(func):
    """Decorator enforcing `organization_id` propagation for background task functions."""
    @wraps(func)
    def wrapper(*args, organization_id=None, property_id=None, **kwargs):
        with tenant_task_context(organization_id=organization_id, property_id=property_id, task_name=func.__name__):
            return func(*args, organization_id=organization_id, property_id=property_id, **kwargs)
    return wrapper
