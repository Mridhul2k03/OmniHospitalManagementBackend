"""Security Gate Log & Cloakroom query selectors."""
from ..models import SecurityGateLog, CloakroomTicket


def get_gate_logs_for_user(user, property_id=None, status_filter=None):
    qs = SecurityGateLog.objects.for_user(user).select_related('property', 'logged_by', 'exited_by')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    return qs


def get_cloakroom_tickets_for_user(user, property_id=None, status_filter=None):
    qs = CloakroomTicket.objects.for_user(user).select_related('property', 'received_by', 'released_by')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    return qs
