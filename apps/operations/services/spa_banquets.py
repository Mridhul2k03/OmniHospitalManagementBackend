"""Spa & Wellness and Banquets & Event Management domain services."""
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from common.finance import assert_positive_money
from apps.billing.services import DepartmentBillingService
from apps.guests.models import GuestProfile
from ..models import BanquetEvent, BanquetVenue, SpaAppointment, SpaService
from ..serializers import (
    serialize_banquet_event,
    serialize_banquet_venue,
    serialize_spa_appointment,
    serialize_spa_service,
)
from .base import parse_decimal, require_authorized_property
from .events import OperationalEventService


SPA_STATUS_TRANSITIONS = {
    'booked': {'in_progress', 'completed', 'cancelled', 'no_show'},
    'in_progress': {'completed', 'cancelled'},
    'completed': set(),
    'cancelled': set(),
    'no_show': set(),
}

BANQUET_STATUS_TRANSITIONS = {
    'inquiry': {'confirmed', 'cancelled'},
    'confirmed': {'in_progress', 'completed', 'cancelled'},
    'in_progress': {'completed', 'cancelled'},
    'completed': set(),
    'cancelled': set(),
}


_parse_dec = parse_decimal


def _parse_dt(raw: str, is_end_date: bool = False) -> datetime:
    if not raw or not str(raw).strip():
        raise ValidationError("Date/time value is required.")
    s = str(raw).strip()
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    # Try full ISO datetime first
    try:
        dt = datetime.fromisoformat(s)
        if len(s) == 10 and is_end_date:
            # Date-only end date covers the full day
            dt = dt.replace(hour=23, minute=59, second=59)
        if dt.tzinfo is not None:
            dt = dt.astimezone(dt_timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        pass
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            dt = datetime.strptime(s, fmt)
            if fmt == '%Y-%m-%d' and is_end_date:
                dt = dt.replace(hour=23, minute=59, second=59)
            return dt
        except ValueError:
            continue
    raise ValidationError(f"Unrecognized date/time format '{raw}'. Use ISO 8601 (YYYY-MM-DD or YYYY-MM-DDTHH:MM).")


class SpaServiceManager:
    """Service managing Spa catalog items."""

    @classmethod
    @transaction.atomic
    def create_service(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for spa service.")
        price = _parse_dec(data.get("price", 0), field_name="price")
        if price < Decimal("0.00"):
            raise ValidationError("Spa service price cannot be negative.")
        duration = int(data.get("durationMinutes", 60))
        if duration < 5:
            raise ValidationError("durationMinutes must be at least 5.")

        svc = SpaService.objects.create(
            organization=organization,
            property=prop,
            category=data.get("category", "Massage"),
            name=data.get("name", "Spa Treatment"),
            duration_minutes=duration,
            price=price,
            description=data.get("description", ""),
            is_active=bool(data.get("isActive", True)),
        )
        return svc

    @classmethod
    @transaction.atomic
    def update_service(cls, svc, data):
        locked = SpaService.objects.select_for_update().get(pk=svc.pk)
        if "name" in data:
            locked.name = data["name"]
        if "category" in data:
            locked.category = data["category"]
        if "description" in data:
            locked.description = data["description"]
        if "durationMinutes" in data:
            dur = int(data["durationMinutes"])
            if dur < 5:
                raise ValidationError("durationMinutes must be at least 5.")
            locked.duration_minutes = dur
        if "price" in data:
            price = _parse_dec(data["price"], field_name="price")
            if price < Decimal("0.00"):
                raise ValidationError("price cannot be negative.")
            locked.price = price
        if "isActive" in data:
            locked.is_active = bool(data["isActive"])
        locked.save()
        return locked


class SpaAppointmentService:
    """Service managing Spa appointments, therapist conflict prevention, status transitions, and folio billing."""

    VALID_STATUSES = {c[0] for c in SpaAppointment.STATUS_CHOICES}

    @classmethod
    def _check_therapist_conflict(cls, organization, prop, therapist_name, start_dt, duration_minutes, exclude_id=None):
        if not therapist_name or not therapist_name.strip():
            return
        new_end = start_dt + timedelta(minutes=duration_minutes)
        qs = SpaAppointment.objects.select_for_update().filter(
            organization=organization,
            property=prop,
            therapist_name__iexact=therapist_name.strip(),
            status__in=('booked', 'in_progress'),
        )
        if exclude_id:
            qs = qs.exclude(id=exclude_id)
        for existing in qs:
            try:
                ex_start = _parse_dt(existing.scheduled_datetime, is_end_date=False)
                ex_end = ex_start + timedelta(minutes=existing.duration_minutes or 60)
                if ex_start < new_end and ex_end > start_dt:
                    raise ValidationError(
                        f"Therapist '{therapist_name}' already has an overlapping spa appointment."
                    )
            except ValidationError as exc:
                if "overlapping" in str(exc):
                    raise

    @classmethod
    @transaction.atomic
    def create_appointment(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for spa appointment.")

        service = None
        if data.get("serviceId"):
            try:
                sid = uuid.UUID(str(data["serviceId"]))
                service = SpaService.objects.filter(organization=organization, id=sid).first()
            except (ValueError, TypeError):
                service = None
            if not service:
                raise ValidationError("Specified spa service does not exist in this organization.")
            if service.property_id and service.property_id != prop.id:
                raise PermissionDenied("Spa service belongs to another property.")
            if not service.is_active:
                raise ValidationError("Selected spa service is currently inactive.")

        guest = None
        if data.get("guestId"):
            try:
                gid = uuid.UUID(str(data["guestId"]))
                guest = GuestProfile.objects.filter(organization=organization, id=gid).first()
            except (ValueError, TypeError):
                guest = None
            if not guest:
                raise ValidationError("Specified guest profile does not exist in this organization.")

        duration = int(data.get("durationMinutes", service.duration_minutes if service else 60))
        if duration < 5:
            raise ValidationError("durationMinutes must be at least 5.")

        amount = _parse_dec(
            data.get("amount", service.price if service else 0),
            field_name="amount",
        )
        if amount < Decimal("0.00"):
            raise ValidationError("Spa appointment amount cannot be negative.")

        sched_str = data.get("scheduledDateTime") or timezone.now().isoformat()
        start_dt = _parse_dt(sched_str, is_end_date=False)
        therapist_name = data.get("therapistName", "")
        cls._check_therapist_conflict(organization, prop, therapist_name, start_dt, duration)

        initial_status = str(data.get("status", "booked")).lower()
        if initial_status not in ('booked', 'in_progress'):
            raise ValidationError("New spa appointments must start in 'booked' or 'in_progress' status.")

        post_to_folio = bool(data.get("postToFolio"))
        folio = None
        if post_to_folio:
            if amount <= Decimal("0.00"):
                raise ValidationError("Spa amount must be greater than zero when posting to folio.")
            folio = DepartmentBillingService.resolve_open_folio(
                user,
                room_number=data.get("roomNumber"),
                folio_id=data.get("folioId"),
                property_obj=prop,
            )
            if not folio:
                return None, None

        guest_name = data.get("guestName") or (guest.full_name if guest else "Guest")
        service_name = data.get("serviceName") or (service.name if service else "Spa Treatment")

        apt = SpaAppointment.objects.create(
            organization=organization,
            property=prop,
            service=service,
            guest=guest,
            guest_name=guest_name,
            room_number=data.get("roomNumber", ""),
            service_name=service_name,
            therapist_name=therapist_name,
            scheduled_datetime=sched_str,
            duration_minutes=duration,
            amount=amount,
            notes=data.get("notes", ""),
            status=initial_status,
        )

        event = None
        if post_to_folio and folio is not None:
            event = DepartmentBillingService.post_department_charge(
                folio=folio,
                department='spa',
                description=f"Spa Treatment: {apt.service_name} ({apt.guest_name})",
                amount=amount,
                posted_by=user,
                idempotency_key=data.get("idempotencyKey") or f"spa-apt-{apt.id}",
            )
            apt.billed_charge_event = event
            apt.billed_at = timezone.now()
            apt.save(update_fields=['billed_charge_event', 'billed_at', 'updated_at'])

        OperationalEventService.emit(
            organization=organization,
            channel='spa',
            event_type='SPA_APPOINTMENT_BOOKED',
            entity_type='SpaAppointment',
            entity_id=apt.id,
            payload=serialize_spa_appointment(apt),
            property_obj=prop,
        )
        return apt, event

    @classmethod
    @transaction.atomic
    def update_appointment(cls, apt, data, actor=None):
        locked = SpaAppointment.objects.select_for_update().select_related('property').get(pk=apt.pk)

        if "therapistName" in data or "scheduledDateTime" in data or "durationMinutes" in data:
            new_therapist = data.get("therapistName", locked.therapist_name)
            new_sched = data.get("scheduledDateTime", locked.scheduled_datetime)
            new_dur = int(data.get("durationMinutes", locked.duration_minutes))
            start_dt = _parse_dt(new_sched, is_end_date=False)
            cls._check_therapist_conflict(
                locked.organization, locked.property, new_therapist, start_dt, new_dur, exclude_id=locked.id
            )
            locked.therapist_name = new_therapist
            locked.scheduled_datetime = new_sched
            locked.duration_minutes = new_dur

        if "status" in data:
            target = str(data["status"]).lower()
            if target not in cls.VALID_STATUSES:
                raise ValidationError(f"Unsupported spa appointment status '{data['status']}'.")
            if target != locked.status:
                allowed = SPA_STATUS_TRANSITIONS.get(locked.status, set())
                if target not in allowed:
                    raise ValidationError(
                        f"Invalid spa appointment transition from '{locked.status}' to '{target}'."
                    )
                locked.status = target

        if "notes" in data:
            locked.notes = data["notes"]

        locked.save()
        OperationalEventService.emit(
            organization=locked.organization,
            channel='spa',
            event_type='SPA_APPOINTMENT_UPDATED',
            entity_type='SpaAppointment',
            entity_id=locked.id,
            payload=serialize_spa_appointment(locked),
            property_obj=locked.property,
        )
        return locked

    @classmethod
    @transaction.atomic
    def post_appointment_to_folio(cls, apt, user, data):
        locked = SpaAppointment.objects.select_for_update().select_related('property', 'billed_charge_event').get(pk=apt.pk)
        idempotency_key = data.get("idempotencyKey") or data.get("idempotency_key")

        if locked.billed_charge_event_id is not None:
            if idempotency_key and locked.billed_charge_event.idempotency_key == idempotency_key:
                return {
                    "success": True,
                    "idempotent": True,
                    "appointmentId": str(locked.id),
                    "folioId": str(locked.billed_charge_event.folio_id),
                    "eventId": locked.billed_charge_event.event_id,
                    "totalCharged": float(locked.billed_charge_event.total_amount),
                }
            raise ValidationError("This spa appointment has already been billed to a folio.")

        if locked.status in ('cancelled', 'no_show'):
            raise ValidationError(f"Cannot bill a '{locked.status}' spa appointment.")

        raw_amount = data.get("amount") if "amount" in data else locked.amount
        amount = assert_positive_money(_parse_dec(raw_amount, field_name="amount"), field_name="amount")

        folio = DepartmentBillingService.resolve_open_folio(
            user,
            room_number=data.get("roomNumber") or locked.room_number,
            folio_id=data.get("folioId"),
            property_obj=locked.property,
        )
        if not folio:
            return None
        if locked.property_id and folio.property_id != locked.property_id:
            raise PermissionDenied("Guest folio belongs to a different property than this spa appointment.")

        event = DepartmentBillingService.post_department_charge(
            folio=folio,
            department='spa',
            description=f"Spa Treatment: {locked.service_name} ({locked.guest_name})",
            amount=amount,
            posted_by=user,
            idempotency_key=idempotency_key or f"spa-apt-{locked.id}",
        )
        locked.billed_charge_event = event
        locked.billed_at = timezone.now()
        locked.amount = amount
        if data.get("roomNumber"):
            locked.room_number = data["roomNumber"]
        locked.save(update_fields=['billed_charge_event', 'billed_at', 'amount', 'room_number', 'updated_at'])

        return {
            "success": True,
            "appointmentId": str(locked.id),
            "folioId": str(folio.id),
            "eventId": event.event_id,
            "totalCharged": float(event.total_amount),
        }


class BanquetVenueService:
    """Service managing banquet venues & availability checks."""

    @classmethod
    @transaction.atomic
    def create_venue(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for banquet venue.")
        hourly_rate = _parse_dec(data.get("hourlyRate", 500), field_name="hourlyRate")
        if hourly_rate < Decimal("0.00"):
            raise ValidationError("hourlyRate cannot be negative.")
        venue = BanquetVenue.objects.create(
            organization=organization,
            property=prop,
            name=data.get("name", "Banquet Hall"),
            capacity_cocktail=max(1, int(data.get("capacityCocktail", 100))),
            capacity_banquet=max(1, int(data.get("capacityBanquet", 80))),
            capacity_theatre=max(1, int(data.get("capacityTheatre", 120))),
            hourly_rate=hourly_rate,
            amenities=data.get("amenities", []),
            is_active=bool(data.get("isActive", True)),
        )
        return venue

    @classmethod
    def check_venue_availability(cls, venue, start_str, end_str, attendee_count=None, setup_style=None, exclude_event_id=None):
        if not venue.is_active:
            return {"available": False, "reason": f"Venue '{venue.name}' is inactive."}

        start_dt = _parse_dt(start_str, is_end_date=False)
        end_dt = _parse_dt(end_str, is_end_date=True)
        if end_dt <= start_dt:
            raise ValidationError("endDate must be after startDate.")

        if attendee_count is not None:
            cnt = int(attendee_count)
            if cnt < 1:
                raise ValidationError("attendeeCount must be at least 1.")
            style = (setup_style or '').lower()
            if style == 'cocktail':
                cap = venue.capacity_cocktail
            elif style == 'banquet':
                cap = venue.capacity_banquet
            elif style == 'theatre':
                cap = venue.capacity_theatre
            else:
                cap = max(venue.capacity_cocktail, venue.capacity_banquet, venue.capacity_theatre)
            if cnt > cap:
                return {
                    "available": False,
                    "reason": f"Attendee count ({cnt}) exceeds venue '{venue.name}' capacity ({cap}).",
                }

        qs = BanquetEvent.objects.filter(
            venue=venue,
            status__in=('confirmed', 'in_progress'),
        )
        if exclude_event_id:
            qs = qs.exclude(id=exclude_event_id)

        for ev in qs:
            try:
                ev_start = _parse_dt(ev.start_date, is_end_date=False)
                ev_end = _parse_dt(ev.end_date, is_end_date=True)
                if ev_start < end_dt and ev_end > start_dt:
                    return {
                        "available": False,
                        "reason": f"Venue '{venue.name}' is already booked for '{ev.title}' ({ev.start_date} - {ev.end_date}).",
                    }
            except ValidationError:
                continue

        return {"available": True, "reason": ""}


class BanquetEventService:
    """Service managing event scheduling, conflict prevention, status transitions, and folio billing."""

    VALID_STATUSES = {c[0] for c in BanquetEvent.STATUS_CHOICES}

    @classmethod
    @transaction.atomic
    def create_event(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for banquet event.")

        venue = None
        if data.get("venueId"):
            try:
                vid = uuid.UUID(str(data["venueId"]))
                venue = BanquetVenue.objects.select_for_update().filter(organization=organization, id=vid).first()
            except (ValueError, TypeError):
                venue = None
            if not venue:
                raise ValidationError("Selected banquet venue does not exist in this organization.")
            if venue.property_id and venue.property_id != prop.id:
                raise PermissionDenied("Banquet venue belongs to another property.")

        start_str = data.get("startDate", "")
        end_str = data.get("endDate", "")
        start_dt = _parse_dt(start_str, is_end_date=False)
        end_dt = _parse_dt(end_str, is_end_date=True)
        if end_dt <= start_dt:
            raise ValidationError("endDate must be after startDate.")

        attendee_count = int(data.get("attendeeCount", 50))
        if attendee_count < 1:
            raise ValidationError("attendeeCount must be at least 1.")

        total_revenue = _parse_dec(data.get("totalRevenue", 0), field_name="totalRevenue")
        if total_revenue < Decimal("0.00"):
            raise ValidationError("totalRevenue cannot be negative.")

        initial_status = str(data.get("status", "confirmed")).lower()
        if initial_status not in ('inquiry', 'confirmed'):
            raise ValidationError("New banquet events must start in 'inquiry' or 'confirmed' status.")

        if venue and initial_status == 'confirmed':
            avail = BanquetVenueService.check_venue_availability(
                venue,
                start_str,
                end_str,
                attendee_count=attendee_count,
                setup_style=data.get("setupStyle"),
            )
            if not avail["available"]:
                raise ValidationError(avail["reason"])
        elif venue:
            # Even inquiries check capacity limits
            max_cap = max(venue.capacity_cocktail, venue.capacity_banquet, venue.capacity_theatre)
            if attendee_count > max_cap:
                raise ValidationError(
                    f"Attendee count ({attendee_count}) exceeds venue '{venue.name}' maximum capacity ({max_cap})."
                )

        ev = BanquetEvent.objects.create(
            organization=organization,
            property=prop,
            venue=venue,
            venue_name=venue.name if venue else data.get("venueName", ""),
            title=data.get("title", "Banquet Event"),
            client_name=data.get("clientName", "Client"),
            client_contact=data.get("clientContact", ""),
            start_date=start_str,
            end_date=end_str,
            attendee_count=attendee_count,
            event_type=data.get("eventType", "Corporate Summit"),
            status=initial_status,
            total_revenue=total_revenue,
            room_block_id=data.get("roomBlockId", ""),
            notes=data.get("notes", ""),
        )
        OperationalEventService.emit(
            organization=organization,
            channel='events',
            event_type='BANQUET_EVENT_CREATED',
            entity_type='BanquetEvent',
            entity_id=ev.id,
            payload=serialize_banquet_event(ev),
            property_obj=prop,
        )
        return ev

    @classmethod
    @transaction.atomic
    def update_event(cls, ev, data, actor=None):
        locked = BanquetEvent.objects.select_for_update().select_related('property', 'venue').get(pk=ev.pk)
        venue = BanquetVenue.objects.select_for_update().get(pk=locked.venue_id) if locked.venue_id else None

        target_status = str(data.get("status", locked.status)).lower()
        if target_status not in cls.VALID_STATUSES:
            raise ValidationError(f"Unsupported banquet event status '{data.get('status')}'.")
        if target_status != locked.status:
            allowed = BANQUET_STATUS_TRANSITIONS.get(locked.status, set())
            if target_status not in allowed:
                raise ValidationError(
                    f"Invalid event status transition from '{locked.status}' to '{target_status}'."
                )

        start_str = data.get("startDate", locked.start_date)
        end_str = data.get("endDate", locked.end_date)
        start_dt = _parse_dt(start_str, is_end_date=False)
        end_dt = _parse_dt(end_str, is_end_date=True)
        if end_dt <= start_dt:
            raise ValidationError("endDate must be after startDate.")

        attendee_count = int(data.get("attendeeCount", locked.attendee_count))
        if attendee_count < 1:
            raise ValidationError("attendeeCount must be at least 1.")

        if venue and target_status in ('confirmed', 'in_progress'):
            avail = BanquetVenueService.check_venue_availability(
                venue,
                start_str,
                end_str,
                attendee_count=attendee_count,
                setup_style=data.get("setupStyle"),
                exclude_event_id=locked.id,
            )
            if not avail["available"]:
                raise ValidationError(avail["reason"])

        locked.status = target_status
        locked.start_date = start_str
        locked.end_date = end_str
        locked.attendee_count = attendee_count
        if "totalRevenue" in data:
            rev = _parse_dec(data["totalRevenue"], field_name="totalRevenue")
            if rev < Decimal("0.00"):
                raise ValidationError("totalRevenue cannot be negative.")
            locked.total_revenue = rev
        if "notes" in data:
            locked.notes = data["notes"]

        locked.save()
        OperationalEventService.emit(
            organization=locked.organization,
            channel='events',
            event_type='BANQUET_EVENT_UPDATED',
            entity_type='BanquetEvent',
            entity_id=locked.id,
            payload=serialize_banquet_event(locked),
            property_obj=locked.property,
        )
        return locked

    @classmethod
    def get_beo_breakdown(cls, ev):
        total_rev = float(ev.total_revenue or Decimal('0.00'))
        venue_rent = round(total_rev * 0.35, 2)
        catering = round(total_rev * 0.58, 2)
        av = round(total_rev - venue_rent - catering, 2)
        return {
            "eventId": str(ev.id),
            "eventTitle": ev.title,
            "clientName": ev.client_name,
            "venueRental": venue_rent,
            "catering": catering,
            "avEquipment": av,
            "total": total_rev,
            "billedChargeEventId": str(ev.billed_charge_event_id) if ev.billed_charge_event_id else None,
            "items": [
                {"id": f"beo-{ev.id}-1", "department": "Venue Rental", "description": f"{ev.venue_name or 'Ballroom'} Space Lease", "amount": venue_rent},
                {"id": f"beo-{ev.id}-2", "department": "Catering & Banquet F&B", "description": f"Banquet Menu ({ev.attendee_count} covers)", "amount": catering},
                {"id": f"beo-{ev.id}-3", "department": "AV & Staging", "description": "Multimedia, Microphones & Sound Engineering", "amount": av},
            ],
        }

    @classmethod
    @transaction.atomic
    def post_event_to_folio(cls, ev, user, data):
        locked = BanquetEvent.objects.select_for_update().select_related('property', 'billed_charge_event').get(pk=ev.pk)
        idempotency_key = data.get("idempotencyKey") or data.get("idempotency_key")

        if locked.billed_charge_event_id is not None:
            if idempotency_key and locked.billed_charge_event.idempotency_key == idempotency_key:
                return {
                    "success": True,
                    "idempotent": True,
                    "eventId": str(locked.id),
                    "folioId": str(locked.billed_charge_event.folio_id),
                    "chargeEventId": locked.billed_charge_event.event_id,
                    "totalCharged": float(locked.billed_charge_event.total_amount),
                }
            raise ValidationError("This banquet event has already been billed to a folio.")

        if locked.status == 'cancelled':
            raise ValidationError("Cannot bill a cancelled banquet event.")

        raw_amount = data.get("amount") if "amount" in data else locked.total_revenue
        amount = assert_positive_money(_parse_dec(raw_amount, field_name="amount"), field_name="amount")

        folio = DepartmentBillingService.resolve_open_folio(
            user,
            room_number=data.get("roomNumber"),
            folio_id=data.get("folioId"),
            property_obj=locked.property,
        )
        if not folio:
            return None
        if locked.property_id and folio.property_id != locked.property_id:
            raise PermissionDenied("Guest folio belongs to a different property than this banquet event.")

        charge_evt = DepartmentBillingService.post_department_charge(
            folio=folio,
            department='banquet',
            description=f"Banquet Event BEO: {locked.title} ({locked.client_name})",
            amount=amount,
            posted_by=user,
            idempotency_key=idempotency_key or f"banquet-event-{locked.id}",
        )
        locked.billed_charge_event = charge_evt
        locked.billed_at = timezone.now()
        locked.save(update_fields=['billed_charge_event', 'billed_at', 'updated_at'])

        emit_audit_event(
            action='BANQUET_EVENT_BILLED',
            resource_type='BanquetEvent',
            resource_id=locked.id,
            actor=user,
            organization=locked.organization,
            metadata={'folio_id': str(folio.id), 'amount': str(amount)},
        )
        return {
            "success": True,
            "eventId": str(locked.id),
            "folioId": str(folio.id),
            "chargeEventId": charge_evt.event_id,
            "totalCharged": float(charge_evt.total_amount),
        }
