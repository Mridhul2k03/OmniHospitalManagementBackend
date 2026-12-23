"""Security Gate Log & Cloakroom serializers with visitor/guest PII masking."""
from ..models import SecurityGateLog, CloakroomSection, CloakroomSlot, CloakroomTicket


PII_CLEARED_ROLES = frozenset({
    'SUPER_ADMIN',
    'ORG_ADMIN',
    'OPERATIONS_DIRECTOR',
    'PROPERTY_MANAGER',
    'SECURITY_STAFF',
    'FRONT_DESK',
})


def _can_view_visitor_pii(viewer) -> bool:
    if viewer is None:
        return True
    if getattr(viewer, 'is_superuser', False):
        return True
    return getattr(viewer, 'role', '') in PII_CLEARED_ROLES


def _mask_name(value: str) -> str:
    if not value:
        return ''
    return ' '.join(f"{p[0]}***" for p in value.strip().split() if p)


def _mask_suffix(value: str) -> str:
    if not value:
        return ''
    s = value.strip()
    return f"***{s[-4:]}" if len(s) >= 4 else "***"


def serialize_gate_log(entry: SecurityGateLog, viewer=None) -> dict:
    can_pii = _can_view_visitor_pii(viewer)
    return {
        "id": str(entry.id),
        "propertyId": str(entry.property_id) if entry.property_id else None,
        "visitorName": entry.visitor_name if can_pii else _mask_name(entry.visitor_name),
        "visitorPhone": entry.visitor_phone if can_pii else _mask_suffix(entry.visitor_phone),
        "purpose": entry.purpose,
        "hostOrDestination": entry.host_or_destination if can_pii else "[RESTRICTED]",
        "entryTime": entry.entry_time,
        "exitTime": entry.exit_time,
        "badgeNumber": entry.badge_number,
        "vehiclePlate": entry.vehicle_plate if can_pii else _mask_suffix(entry.vehicle_plate),
        "idVerified": entry.id_verified,
        "status": entry.status,
    }


def serialize_cloakroom_ticket(tkt: CloakroomTicket, viewer=None) -> dict:
    can_pii = _can_view_visitor_pii(viewer)
    return {
        "id": str(tkt.id),
        "ticketNumber": tkt.ticket_number,
        "propertyId": str(tkt.property_id) if tkt.property_id else None,
        "slotId": str(tkt.slot_id) if tkt.slot_id else None,
        "ownerName": tkt.owner_name if can_pii else _mask_name(tkt.owner_name),
        "roomNumber": tkt.room_number,
        "contactPhone": tkt.contact_phone if can_pii else _mask_suffix(tkt.contact_phone),
        "itemCount": tkt.item_count,
        "itemDescriptions": tkt.item_descriptions,
        "storageRackLocation": tkt.storage_rack_location,
        "issuedAt": tkt.issued_at_display or (tkt.created_at.strftime("%Y-%m-%d %H:%M") if tkt.created_at else ""),
        "releasedAt": tkt.released_at_display,
        "status": tkt.status,
    }


def _get_active_stored_ticket(slot: CloakroomSlot):
    if slot.status != 'occupied':
        return None
    prefetched = getattr(slot, '_prefetched_objects_cache', {}).get('tickets')
    if prefetched is not None:
        stored = [t for t in prefetched if t.status == 'stored']
        stored.sort(key=lambda t: t.created_at, reverse=True)
        return stored[0] if stored else None
    return slot.tickets.filter(status='stored').order_by('-created_at').first()


def serialize_cloakroom_slot(slot: CloakroomSlot, viewer=None) -> dict:
    can_pii = _can_view_visitor_pii(viewer)
    active_tkt = _get_active_stored_ticket(slot)
    guest_name = None
    if active_tkt:
        guest_name = active_tkt.owner_name if can_pii else _mask_name(active_tkt.owner_name)
    return {
        "id": str(slot.id),
        "propertyId": str(slot.property_id),
        "sectionId": str(slot.section_id),
        "sectionName": slot.section.name,
        "sectionCode": slot.section.code,
        "category": slot.section.category,
        "slotNumber": slot.slot_number,
        "status": slot.status,
        "activeTicketId": str(active_tkt.id) if active_tkt else None,
        "activeTicketNumber": active_tkt.ticket_number if active_tkt else None,
        "activeGuestName": guest_name,
        "notes": slot.notes,
    }


def serialize_cloakroom_section(section: CloakroomSection, viewer=None) -> dict:
    prefetched = getattr(section, '_prefetched_objects_cache', {}).get('slots')
    if prefetched is not None:
        slots = sorted(prefetched, key=lambda s: s.slot_number)
    else:
        slots = list(section.slots.select_related('section').order_by('slot_number'))

    total_slots = len(slots)
    available_slots = sum(1 for s in slots if s.status == 'available')
    occupied_slots = sum(1 for s in slots if s.status == 'occupied')

    return {
        "id": str(section.id),
        "propertyId": str(section.property_id),
        "name": section.name,
        "code": section.code,
        "category": section.category,
        "description": section.description,
        "totalSlots": total_slots,
        "availableSlots": available_slots,
        "occupiedSlots": occupied_slots,
        "slots": [serialize_cloakroom_slot(s, viewer=viewer) for s in slots],
    }
