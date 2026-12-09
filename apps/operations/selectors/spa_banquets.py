"""Spa & Wellness and Banquets & Events query selectors."""
from ..models import BanquetEvent, BanquetVenue, SpaAppointment, SpaService


def get_spa_services_for_user(user, property_id=None, category=None, active_only=False):
    qs = SpaService.objects.for_user(user).select_related('property')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if category:
        qs = qs.filter(category__iexact=category)
    if active_only:
        qs = qs.filter(is_active=True)
    return qs


def get_spa_appointments_for_user(user, property_id=None, status_filter=None, therapist=None):
    qs = SpaAppointment.objects.for_user(user).select_related('property', 'service', 'guest', 'billed_charge_event')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    if therapist:
        qs = qs.filter(therapist_name__iexact=therapist)
    return qs


def get_banquet_venues_for_user(user, property_id=None, active_only=False):
    qs = BanquetVenue.objects.for_user(user).select_related('property')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if active_only:
        qs = qs.filter(is_active=True)
    return qs


def get_banquet_events_for_user(user, property_id=None, status_filter=None, venue_id=None):
    qs = BanquetEvent.objects.for_user(user).select_related('property', 'venue', 'billed_charge_event')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    if venue_id:
        qs = qs.filter(venue_id=venue_id)
    return qs
