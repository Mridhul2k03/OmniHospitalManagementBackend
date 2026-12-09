"""OTA Channels and Human Resources query selectors."""
from ..models import ChannelMapping, OTAChannel, StaffAttendance


def get_ota_channels_for_user(user, property_id=None, enabled_only=False):
    qs = OTAChannel.objects.for_user(user).select_related('property')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if enabled_only:
        qs = qs.filter(is_enabled=True)
    return qs


def get_channel_mappings_for_user(user, channel_id=None, property_id=None):
    qs = ChannelMapping.objects.for_user(user).select_related('property', 'channel__property')
    if channel_id:
        qs = qs.filter(channel_id=channel_id)
    if property_id:
        qs = qs.filter(property_id=property_id)
    return qs


def get_staff_attendance_for_user(user, property_id=None, department=None, status_filter=None, attendance_date=None):
    qs = StaffAttendance.objects.for_user(user).select_related('property', 'user')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if department and department.lower() not in ('all', ''):
        qs = qs.filter(department__iexact=department)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    if attendance_date:
        qs = qs.filter(attendance_date=attendance_date)
    return qs
