"""Shared organization, property resolution, and numeric parsing helpers for operations."""
import uuid
from decimal import Decimal, InvalidOperation
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.properties.models import Property
from common.tenancy.access import (
    filter_queryset_by_property_scope,
    resolve_effective_organization,
)


def parse_decimal(value, default='0.00', field_name='amount', quantize_to='0.01') -> Decimal:
    """Parse monetary or quantity decimals safely without duplicating try/except logic across services."""
    if value is None or value == '':
        return Decimal(default)
    try:
        dec = Decimal(str(value))
        return dec.quantize(Decimal(quantize_to)) if quantize_to else dec
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError(f"Invalid decimal value for '{field_name}'.")


def resolve_user_organization(request):
    """Resolve authoritative organization from tenant context or authenticated user."""
    org = getattr(request, 'tenant', None) or getattr(request, 'organization', None)
    if org:
        return org
    user = getattr(request, 'user', None)
    if user and getattr(user, 'is_authenticated', False):
        return resolve_effective_organization(user)
    return None


def resolve_property(organization, property_id=None, user=None):
    """Resolve an authorized property belonging to the given organization."""
    if not organization:
        return None
    qs = Property.objects.filter(organization=organization)
    if user is not None:
        qs = filter_queryset_by_property_scope(qs, user, property_field='self')
    if property_id:
        try:
            parsed = uuid.UUID(str(property_id))
        except (ValueError, TypeError):
            return None
        return qs.filter(id=parsed).first()
    return qs.first()


def require_authorized_property(organization, user, property_id=None, request=None):
    """
    Resolve property within user's authorized scope.
    If an explicit property_id is provided and invalid/unauthorized, fail closed with PermissionDenied.
    """
    explicit_id = property_id or (
        getattr(getattr(request, 'active_property', None), 'id', None) if request is not None else None
    )
    if explicit_id:
        prop = resolve_property(organization, property_id=explicit_id, user=user)
        if not prop:
            raise PermissionDenied("You do not have access to the specified property.")
        return prop
    return resolve_property(organization, property_id=None, user=user)
