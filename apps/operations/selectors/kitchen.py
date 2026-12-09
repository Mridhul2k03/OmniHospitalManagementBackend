"""Kitchen Display System (KDS), KOT, and Real-Time Event Replay query selectors."""
from ..models import KitchenStation, KOTTicket, OperationalEvent


def get_kitchen_stations_for_user(user, property_id=None, active_only=True):
    qs = KitchenStation.objects.for_user(user).select_related('property')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if active_only:
        qs = qs.filter(is_active=True)
    return qs


def get_kot_tickets_for_user(user, station=None, status_filter=None, priority=None, property_id=None):
    qs = (
        KOTTicket.objects.for_user(user)
        .select_related('property', 'station', 'order')
        .prefetch_related('items__order_item__menu_item')
    )
    if station and station.lower() not in ('all', ''):
        qs = qs.filter(station__code__iexact=station)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status__iexact=status_filter)
    if priority and priority.lower() not in ('all', ''):
        qs = qs.filter(priority__iexact=priority)
    if property_id:
        qs = qs.filter(property_id=property_id)
    return qs


def get_operational_events_since(user, channel='kot', since=0, property_id=None):
    qs = OperationalEvent.objects.for_user(user).filter(
        sequence_number__gt=since,
    )
    if channel and channel != 'all':
        qs = qs.filter(channel=channel)
    if property_id:
        qs = qs.filter(property_id=property_id)
    return qs.order_by('sequence_number')[:200]


def get_authorized_operational_events_since(user, channel='kot', since=0, property_id=None):
    """Replay events strictly filtered to the user's organization & authorized properties."""
    return get_operational_events_since(
        user,
        channel=channel,
        since=since,
        property_id=property_id,
    )
