"""Dining POS query selectors."""
from django.db.models import Prefetch
from ..models import DiningOrder, DiningTable, MenuItem


def get_dining_tables_for_user(user, property_id=None, status_filter=None):
    active_orders = DiningOrder.objects.filter(
        status__in=['draft', 'sent', 'preparing', 'ready', 'served', 'billing']
    ).order_by('-created_at')
    qs = (
        DiningTable.objects.for_user(user)
        .select_related('property', 'section', 'current_server')
        .prefetch_related(Prefetch('orders', queryset=active_orders, to_attr='_active_orders'))
    )
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter:
        qs = qs.filter(status=status_filter)
    return qs


def get_menu_items_for_user(user, category=None, station=None, property_id=None, available_only=False):
    qs = MenuItem.objects.for_user(user).select_related('property', 'category')
    if category:
        qs = qs.filter(category__name__iexact=category)
    if station:
        qs = qs.filter(station__iexact=station)
    if property_id:
        qs = qs.filter(property_id=property_id)
    if available_only:
        qs = qs.filter(is_available=True)
    return qs


def get_dining_orders_for_user(user, status_filter=None, table_id=None, property_id=None):
    qs = (
        DiningOrder.objects.for_user(user)
        .select_related('property', 'table', 'server', 'folio', 'billed_charge_event')
        .prefetch_related('items__menu_item', 'kot_tickets')
    )
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status__iexact=status_filter)
    if table_id:
        qs = qs.filter(table_id=table_id)
    if property_id:
        qs = qs.filter(property_id=property_id)
    return qs
