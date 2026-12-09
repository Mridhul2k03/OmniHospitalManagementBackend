"""Dynamic pricing query selectors."""
from django.db.models import Q

from common.tenancy.access import filter_queryset_by_property_scope, resolve_effective_organization
from .models import DynamicPricingRule


def get_pricing_rules_for_user(user, property_id=None, active_only=False):
    org = resolve_effective_organization(user)
    if not org or not getattr(user, 'is_authenticated', False):
        return DynamicPricingRule.objects.none()

    qs = DynamicPricingRule.objects.filter(organization=org).select_related('room_type', 'room_type__property')
    qs = filter_queryset_by_property_scope(qs, user, property_field='room_type__property')
    if property_id:
        qs = qs.filter(room_type__property_id=property_id)
    if active_only:
        qs = qs.filter(is_active=True)
    return qs.order_by('-is_manual_override', 'priority', '-updated_at', '-created_at')


def get_active_rules_for_room_type(organization, room_type, target_date=None):
    qs = DynamicPricingRule.objects.filter(
        organization=organization,
        room_type=room_type,
        is_active=True,
    ).select_related('room_type')
    if target_date is not None:
        qs = qs.filter(
            (Q(effective_from__isnull=True) | Q(effective_from__lte=target_date))
            & (Q(effective_to__isnull=True) | Q(effective_to__gte=target_date))
        )
    return qs.order_by('-is_manual_override', 'priority', '-updated_at', '-created_at')
