"""Maintenance and engineering query selectors."""
from ..models import MaintenanceTicket


def get_maintenance_tickets_for_user(user, status_filter=None, priority=None, property_id=None, assigned_to_id=None, room_id=None):
    qs = MaintenanceTicket.objects.for_user(user).select_related('property', 'room', 'category', 'assigned_to', 'reported_by')
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    if priority and priority.lower() not in ('all', ''):
        qs = qs.filter(priority=priority)
    if property_id:
        qs = qs.filter(property_id=property_id)
    if assigned_to_id:
        qs = qs.filter(assigned_to_id=assigned_to_id)
    if room_id:
        qs = qs.filter(room_id=room_id)
    return qs
