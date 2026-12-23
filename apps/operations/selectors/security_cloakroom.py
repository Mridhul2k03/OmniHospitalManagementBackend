"""Security Gate Log & Cloakroom query selectors."""
from django.db.models import Prefetch
from ..models import SecurityGateLog, CloakroomSection, CloakroomSlot, CloakroomTicket


def get_gate_logs_for_user(user, property_id=None, status_filter=None):
    qs = SecurityGateLog.objects.for_user(user).select_related('property', 'logged_by', 'exited_by')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    return qs


def get_cloakroom_tickets_for_user(user, property_id=None, status_filter=None):
    qs = CloakroomTicket.objects.for_user(user).select_related('property', 'slot', 'slot__section', 'received_by', 'released_by')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    return qs


def get_cloakroom_sections_for_user(user, property_id=None):
    slots_qs = (
        CloakroomSlot.objects.for_user(user)
        .select_related('section', 'property')
        .order_by('slot_number')
        .prefetch_related(
            Prefetch(
                'tickets',
                queryset=CloakroomTicket.objects.filter(status='stored').order_by('-created_at'),
            )
        )
    )
    qs = (
        CloakroomSection.objects.for_user(user)
        .select_related('property')
        .order_by('code', 'name')
        .prefetch_related(Prefetch('slots', queryset=slots_qs))
    )
    if property_id:
        qs = qs.filter(property_id=property_id)
    return qs
