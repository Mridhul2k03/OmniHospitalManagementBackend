"""Loyalty query selectors with organization and optional property scoping."""
from django.db.models import Q

from common.tenancy.access import get_authorized_property_ids, resolve_effective_organization
from .models import GuestReview, LoyaltyMember, PromoCampaign


def _scope_loyalty_qs(user, model, property_id=None):
    org = resolve_effective_organization(user)
    if not org or not getattr(user, 'is_authenticated', False):
        return model.objects.none()

    qs = model.objects.filter(organization=org).select_related('property')
    allowed_ids = get_authorized_property_ids(user, org)
    if allowed_ids is not None:
        if not allowed_ids:
            qs = qs.filter(property__isnull=True)
        else:
            qs = qs.filter(Q(property__isnull=True) | Q(property_id__in=allowed_ids))
    if property_id:
        qs = qs.filter(property_id=property_id)
    return qs


def get_loyalty_members_for_user(user, property_id=None):
    return _scope_loyalty_qs(user, LoyaltyMember, property_id=property_id)


def get_guest_reviews_for_user(user, property_id=None):
    return _scope_loyalty_qs(user, GuestReview, property_id=property_id).order_by('-review_date', '-created_at')


def get_promo_campaigns_for_user(user, property_id=None):
    return _scope_loyalty_qs(user, PromoCampaign, property_id=property_id)
