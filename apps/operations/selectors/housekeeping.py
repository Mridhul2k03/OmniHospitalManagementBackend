"""Housekeeping and Lost & Found query selectors."""
from ..models import HousekeepingTask, LostAndFoundItem


def get_housekeeping_tasks_for_user(user, status_filter=None, property_id=None, priority=None, assigned_to_id=None, room_id=None):
    qs = HousekeepingTask.objects.for_user(user).select_related(
        'property', 'room__property', 'room__floor', 'room__room_type', 'task_type', 'assigned_to', 'inspected_by'
    )
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    if property_id:
        qs = qs.filter(property_id=property_id)
    if priority and priority.lower() not in ('all', ''):
        qs = qs.filter(priority=priority)
    if assigned_to_id:
        qs = qs.filter(assigned_to_id=assigned_to_id)
    if room_id:
        qs = qs.filter(room_id=room_id)
    return qs


def get_lost_found_for_user(user, status_filter=None, property_id=None, category=None):
    qs = LostAndFoundItem.objects.for_user(user).select_related('property', 'room', 'found_by', 'verified_by')
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    if property_id:
        qs = qs.filter(property_id=property_id)
    if category and category.lower() not in ('all', ''):
        qs = qs.filter(category=category)
    return qs
