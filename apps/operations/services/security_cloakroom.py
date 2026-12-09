"""Security Gate Log & Cloakroom Luggage domain services."""
import uuid
from datetime import datetime, timezone as dt_timezone
from django.db import transaction
from rest_framework.exceptions import ValidationError

from common.auditing import emit_audit_event
from ..models import CloakroomTicket, SecurityGateLog
from ..serializers import serialize_cloakroom_ticket, serialize_gate_log
from .base import require_authorized_property
from .events import OperationalEventService


class SecurityGateService:
    """Service enforcing visitor gate entry & exit state transitions with audit trail."""

    @classmethod
    @transaction.atomic
    def record_entry(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for security gate log.")

        entry = SecurityGateLog.objects.create(
            organization=organization,
            property=prop,
            visitor_name=data.get("visitorName", "Visitor"),
            visitor_phone=data.get("visitorPhone", ""),
            purpose=data.get("purpose", "Guest"),
            host_or_destination=data.get("hostOrDestination", ""),
            entry_time=data.get("entryTime") or datetime.now(dt_timezone.utc).strftime("%H:%M"),
            badge_number=data.get("badgeNumber") or f"PASS-{uuid.uuid4().hex[:5].upper()}",
            vehicle_plate=data.get("vehiclePlate", ""),
            id_verified=bool(data.get("idVerified", False)),
            notes=data.get("notes", ""),
            logged_by=user if user and getattr(user, 'is_authenticated', False) else None,
            status="inside",
        )
        emit_audit_event(
            action='SECURITY_GATE_ENTRY',
            resource_type='SecurityGateLog',
            resource_id=entry.id,
            actor=user,
            organization=organization,
            metadata={'badge_number': entry.badge_number, 'property_id': str(prop.id)},
        )
        OperationalEventService.emit(
            organization=organization,
            channel='security',
            event_type='SECURITY_GATE_ENTRY',
            entity_type='SecurityGateLog',
            entity_id=entry.id,
            payload=serialize_gate_log(entry),
            property_obj=prop,
        )
        return entry

    @classmethod
    @transaction.atomic
    def record_exit(cls, entry, actor=None, notes=None):
        locked = SecurityGateLog.objects.select_for_update().select_related('property').get(pk=entry.pk)
        if locked.status != 'inside':
            raise ValidationError(f"Gate entry has already exited (status: '{locked.status}').")

        locked.status = 'exited'
        locked.exit_time = datetime.now(dt_timezone.utc).strftime("%H:%M")
        locked.exited_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
        if notes is not None:
            locked.notes = notes
        locked.save(update_fields=['status', 'exit_time', 'exited_by', 'notes', 'updated_at'])

        emit_audit_event(
            action='SECURITY_GATE_EXIT',
            resource_type='SecurityGateLog',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={'badge_number': locked.badge_number},
        )
        OperationalEventService.emit(
            organization=locked.organization,
            channel='security',
            event_type='SECURITY_GATE_EXIT',
            entity_type='SecurityGateLog',
            entity_id=locked.id,
            payload=serialize_gate_log(locked),
            property_obj=locked.property,
        )
        return locked


class CloakroomService:
    """Service managing luggage deposit & release workflows with duplicate-release prevention."""

    @classmethod
    @transaction.atomic
    def issue_ticket(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for cloakroom ticket.")

        item_count = int(data.get("itemCount", 1))
        if item_count < 1:
            raise ValidationError("itemCount must be at least 1.")

        ticket = CloakroomTicket.objects.create(
            organization=organization,
            property=prop,
            ticket_number=data.get("ticketNumber") or f"CLOAK-{uuid.uuid4().hex[:5].upper()}",
            owner_name=data.get("ownerName", "Guest"),
            room_number=data.get("roomNumber", ""),
            contact_phone=data.get("contactPhone", ""),
            item_count=item_count,
            item_descriptions=data.get("itemDescriptions", ""),
            storage_rack_location=data.get("storageRackLocation", ""),
            issued_at_display=datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M"),
            received_by=user if user and getattr(user, 'is_authenticated', False) else None,
            notes=data.get("notes", ""),
            status="stored",
        )
        emit_audit_event(
            action='CLOAKROOM_TICKET_ISSUED',
            resource_type='CloakroomTicket',
            resource_id=ticket.id,
            actor=user,
            organization=organization,
            metadata={'ticket_number': ticket.ticket_number, 'property_id': str(prop.id)},
        )
        OperationalEventService.emit(
            organization=organization,
            channel='security',
            event_type='CLOAKROOM_TICKET_ISSUED',
            entity_type='CloakroomTicket',
            entity_id=ticket.id,
            payload=serialize_cloakroom_ticket(ticket),
            property_obj=prop,
        )
        return ticket

    @classmethod
    @transaction.atomic
    def release_ticket(cls, ticket, actor=None, notes=None):
        locked = CloakroomTicket.objects.select_for_update().select_related('property').get(pk=ticket.pk)
        if locked.status != 'stored':
            raise ValidationError(f"Cloakroom ticket {locked.ticket_number} has already been {locked.status}.")

        locked.status = "released"
        locked.released_at_display = datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M")
        locked.released_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
        if notes is not None:
            locked.notes = notes
        locked.save(update_fields=['status', 'released_at_display', 'released_by', 'notes', 'updated_at'])

        emit_audit_event(
            action='CLOAKROOM_TICKET_RELEASED',
            resource_type='CloakroomTicket',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={'ticket_number': locked.ticket_number},
        )
        OperationalEventService.emit(
            organization=locked.organization,
            channel='security',
            event_type='CLOAKROOM_TICKET_RELEASED',
            entity_type='CloakroomTicket',
            entity_id=locked.id,
            payload=serialize_cloakroom_ticket(locked),
            property_obj=locked.property,
        )
        return locked
