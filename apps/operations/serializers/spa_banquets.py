"""Spa & Wellness and Banquets & Event Management serializers."""
from ..models import BanquetEvent, BanquetVenue, SpaAppointment, SpaService


def _can_view_guest_pii(viewer) -> bool:
    if viewer is None or getattr(viewer, 'is_superuser', False):
        return True
    return getattr(viewer, 'role', '') != 'SHAREHOLDER'


def _mask_name(value: str) -> str:
    if not value:
        return ''
    return ' '.join(f"{p[0]}***" for p in value.strip().split() if p)


def _mask_suffix(value: str) -> str:
    if not value:
        return ''
    s = value.strip()
    return f"***{s[-4:]}" if len(s) >= 4 else "***"


def serialize_spa_service(svc: SpaService) -> dict:
    return {
        "id": str(svc.id),
        "propertyId": str(svc.property_id) if svc.property_id else None,
        "category": svc.category,
        "name": svc.name,
        "durationMinutes": svc.duration_minutes,
        "price": float(svc.price),
        "description": svc.description,
        "isActive": svc.is_active,
    }


def serialize_spa_appointment(apt: SpaAppointment, viewer=None) -> dict:
    can_pii = _can_view_guest_pii(viewer)
    return {
        "id": str(apt.id),
        "propertyId": str(apt.property_id) if apt.property_id else None,
        "serviceId": str(apt.service_id) if apt.service_id else None,
        "guestId": str(apt.guest_id) if apt.guest_id else None,
        "guestName": apt.guest_name if can_pii else _mask_name(apt.guest_name),
        "roomNumber": apt.room_number,
        "serviceName": apt.service_name,
        "therapistName": apt.therapist_name,
        "scheduledDateTime": apt.scheduled_datetime,
        "durationMinutes": apt.duration_minutes,
        "amount": float(apt.amount),
        "billedChargeEventId": str(apt.billed_charge_event_id) if apt.billed_charge_event_id else None,
        "billedAt": apt.billed_at.isoformat() if apt.billed_at else None,
        "notes": apt.notes,
        "status": apt.status,
    }


def serialize_banquet_venue(venue: BanquetVenue) -> dict:
    return {
        "id": str(venue.id),
        "propertyId": str(venue.property_id) if venue.property_id else None,
        "name": venue.name,
        "capacityCocktail": venue.capacity_cocktail,
        "capacityBanquet": venue.capacity_banquet,
        "capacityTheatre": venue.capacity_theatre,
        "hourlyRate": float(venue.hourly_rate),
        "amenities": venue.amenities or [],
        "isActive": venue.is_active,
    }


def serialize_banquet_event(ev: BanquetEvent, viewer=None) -> dict:
    can_pii = _can_view_guest_pii(viewer)
    return {
        "id": str(ev.id),
        "propertyId": str(ev.property_id) if ev.property_id else None,
        "title": ev.title,
        "clientName": ev.client_name if can_pii else _mask_name(ev.client_name),
        "clientContact": ev.client_contact if can_pii else _mask_suffix(ev.client_contact),
        "venueId": str(ev.venue_id) if ev.venue_id else None,
        "venueName": ev.venue.name if ev.venue else ev.venue_name,
        "startDate": ev.start_date,
        "endDate": ev.end_date,
        "attendeeCount": ev.attendee_count,
        "eventType": ev.event_type,
        "status": ev.status,
        "totalRevenue": float(ev.total_revenue),
        "billedChargeEventId": str(ev.billed_charge_event_id) if ev.billed_charge_event_id else None,
        "billedAt": ev.billed_at.isoformat() if ev.billed_at else None,
        "roomBlockId": ev.room_block_id,
        "notes": ev.notes,
    }
