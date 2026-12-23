"""Maintenance & Engineering work order services with room availability integration."""
import uuid
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from common.tenancy.access import get_authorized_property_ids
from apps.accounts.models import User
from apps.rooms.models import Room
from ..models import MaintenanceCategory, MaintenanceLog, MaintenanceTicket
from ..serializers import serialize_maintenance_ticket
from .base import require_authorized_property
from .events import OperationalEventService


MAINTENANCE_STATUS_TRANSITIONS = {
    'open': {'triaged', 'assigned', 'in_progress', 'on_hold', 'waiting_parts', 'waiting_vendor', 'completed', 'cancelled'},
    'triaged': {'assigned', 'in_progress', 'on_hold', 'waiting_parts', 'waiting_vendor', 'completed', 'cancelled'},
    'assigned': {'in_progress', 'on_hold', 'waiting_parts', 'waiting_vendor', 'completed', 'cancelled'},
    'in_progress': {'on_hold', 'waiting_parts', 'waiting_vendor', 'completed', 'cancelled'},
    'on_hold': {'assigned', 'in_progress', 'waiting_parts', 'waiting_vendor', 'completed', 'cancelled'},
    'waiting_parts': {'in_progress', 'on_hold', 'waiting_vendor', 'completed', 'cancelled'},
    'waiting_vendor': {'in_progress', 'on_hold', 'waiting_parts', 'completed', 'cancelled'},
    'completed': {'verified', 'closed', 'in_progress'},
    'verified': {'closed', 'in_progress'},
    'closed': set(),
    'cancelled': set(),
}

ACTIVE_TICKET_STATUSES = (
    'open', 'triaged', 'assigned', 'in_progress',
    'on_hold', 'waiting_parts', 'waiting_vendor',
)
TERMINAL_OR_RESOLVED_STATUSES = {'completed', 'verified', 'closed', 'cancelled'}


class MaintenanceService:
    """Authoritative Maintenance work order, priority, technician dispatch, and room availability service."""

    VALID_STATUSES = {c[0] for c in MaintenanceTicket.STATUS_CHOICES}
    VALID_PRIORITIES = {c[0] for c in MaintenanceTicket.PRIORITY_CHOICES}
    PRIORITY_ALIASES = {
        'normal': 'medium',
    }

    @classmethod
    def _normalize_priority(cls, raw_priority, default='medium') -> str:
        val = str(raw_priority if raw_priority is not None else default).strip().lower()
        val = cls.PRIORITY_ALIASES.get(val, val)
        if val not in cls.VALID_PRIORITIES:
            raise ValidationError(f"Unsupported maintenance priority '{raw_priority}'.")
        return val

    @classmethod
    def _validate_technician(cls, organization, property_obj, technician_id):
        try:
            parsed = uuid.UUID(str(technician_id))
        except (ValueError, TypeError):
            raise ValidationError("Invalid technicianId format.")
        tech = User.objects.filter(organization=organization, id=parsed, is_active=True).first()
        if not tech:
            raise ValidationError("Assigned technician does not exist in this organization.")
        if property_obj is not None:
            allowed_ids = get_authorized_property_ids(tech, organization)
            if allowed_ids is not None and property_obj.id not in allowed_ids:
                raise PermissionDenied("Technician does not have access to this property.")
        return tech

    @classmethod
    def _block_room_for_maintenance(cls, room, ticket):
        if room.status == 'OCCUPIED':
            raise ValidationError(
                f"Cannot block Room {room.room_number} for maintenance while it is OCCUPIED; transfer or check out the guest first."
            )
        if room.status != 'MAINTENANCE':
            ticket.room_status_before = room.status
            room.status = 'MAINTENANCE'
            room.save(update_fields=['status'])

    @classmethod
    def _release_room_if_clear(cls, room, ticket, actor=None, restore_available=False):
        if not room:
            return
        other_blocking = MaintenanceTicket.objects.filter(
            room=room,
            blocks_room=True,
            status__in=ACTIVE_TICKET_STATUSES,
        ).exclude(pk=ticket.pk).exists()
        if other_blocking or room.status != 'MAINTENANCE':
            return

        if restore_available:
            room.status = 'AVAILABLE'
            room.save(update_fields=['status'])
            return

        # Standard hospitality handoff: post-maintenance room goes DIRTY + turnover housekeeping check
        room.status = 'DIRTY'
        room.save(update_fields=['status'])
        from apps.frontoffice.services import _create_turnover_housekeeping_task
        _create_turnover_housekeeping_task(room.property.organization, room)

    @classmethod
    @transaction.atomic
    def create_ticket(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for organization.")

        priority = cls._normalize_priority(data.get("priority", "medium"))

        cat_code = (data.get("category") or "general").lower()[:32]
        category, _ = MaintenanceCategory.objects.get_or_create(
            organization=organization,
            code=cat_code,
            defaults={"name": cat_code.title(), "property": prop},
        )

        room = None
        if data.get("roomId"):
            try:
                room = Room.objects.select_for_update().filter(property=prop, id=uuid.UUID(str(data["roomId"]))).first()
            except (ValueError, TypeError):
                room = None
            if not room:
                raise ValidationError("Room not found in the specified property.")
        elif data.get("roomNumber"):
            room = Room.objects.select_for_update().filter(property=prop, room_number=data["roomNumber"]).first()
            if not room:
                raise ValidationError(f"Room '{data['roomNumber']}' not found in property {prop.name}.")

        explicit_block = data.get("blockRoom")
        if explicit_block is None:
            blocks_room = bool(room is not None and priority in ('urgent', 'critical', 'emergency') and room.status != 'OCCUPIED')
        else:
            blocks_room = bool(explicit_block)
            if blocks_room and not room:
                raise ValidationError("blockRoom=True requires an associated roomId or roomNumber.")

        estimated_cost = None
        if data.get("estimatedCost") is not None and str(data.get("estimatedCost")).strip() != "":
            try:
                estimated_cost = Decimal(str(data["estimatedCost"]))
                if estimated_cost < Decimal("0.00"):
                    raise ValidationError("estimatedCost cannot be negative.")
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError("Invalid estimatedCost decimal format.")

        area_val = data.get("area") or data.get("location") or (f"Room {room.room_number}" if room else "Guest Room")
        ticket = MaintenanceTicket(
            organization=organization,
            property=prop,
            room=room,
            ticket_number=f"MNT-{uuid.uuid4().hex[:6].upper()}",
            area=area_val,
            title=data.get("title", "Maintenance Request"),
            description=data.get("description", ""),
            category=category,
            priority=priority,
            status="open",
            estimated_cost=estimated_cost,
            blocks_room=blocks_room,
            reported_by=user if user and getattr(user, 'is_authenticated', False) else None,
        )

        if room and blocks_room:
            cls._block_room_for_maintenance(room, ticket)

        ticket.save()
        MaintenanceLog.objects.create(
            organization=organization,
            ticket=ticket,
            user=user if user and getattr(user, 'is_authenticated', False) else None,
            action="Ticket created",
            new_status="open",
            notes="Room placed in MAINTENANCE status" if blocks_room else "",
        )
        OperationalEventService.emit(
            organization=organization,
            channel='maintenance',
            event_type='MAINTENANCE_TICKET_CREATED',
            entity_type='MaintenanceTicket',
            entity_id=ticket.id,
            payload=serialize_maintenance_ticket(ticket),
            property_obj=prop,
        )
        return ticket

    @classmethod
    @transaction.atomic
    def assign_technician(cls, ticket, technician_id=None, technician_name='', priority=None, target_status=None, actor=None):
        locked = MaintenanceTicket.objects.select_for_update().select_related('property', 'room').get(pk=ticket.pk)
        old_status = locked.status

        if locked.status in ('closed', 'cancelled'):
            raise ValidationError(f"Cannot assign technician to a '{locked.status}' ticket.")

        if technician_id:
            locked.assigned_to = cls._validate_technician(locked.organization, locked.property, technician_id)

        if priority is not None:
            locked.priority = cls._normalize_priority(priority)

        desired = str(target_status or 'in_progress').lower()
        if desired != locked.status:
            allowed = MAINTENANCE_STATUS_TRANSITIONS.get(locked.status, set())
            if desired not in allowed:
                raise ValidationError(f"Cannot transition ticket from '{locked.status}' to '{desired}'.")
            locked.status = desired
        if locked.status == 'in_progress' and not locked.started_at:
            locked.started_at = timezone.now()

        locked.save()
        MaintenanceLog.objects.create(
            organization=locked.organization,
            ticket=locked,
            user=actor if actor and getattr(actor, 'is_authenticated', False) else None,
            action="Technician assigned",
            old_status=old_status,
            new_status=locked.status,
            notes=technician_name or (locked.assigned_to.full_name if locked.assigned_to else ""),
        )
        emit_audit_event(
            action='MAINTENANCE_TICKET_ASSIGNED',
            resource_type='MaintenanceTicket',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={'technician_id': str(locked.assigned_to_id) if locked.assigned_to_id else None},
        )
        OperationalEventService.emit(
            organization=locked.organization,
            channel='maintenance',
            event_type='MAINTENANCE_TICKET_ASSIGNED',
            entity_type='MaintenanceTicket',
            entity_id=locked.id,
            payload=serialize_maintenance_ticket(locked),
            property_obj=locked.property,
        )
        return locked

    @classmethod
    @transaction.atomic
    def update_ticket(cls, ticket, data, actor=None):
        locked = MaintenanceTicket.objects.select_for_update().select_related('property', 'room').get(pk=ticket.pk)
        old_status = locked.status
        old_priority = locked.priority
        room = Room.objects.select_for_update().get(pk=locked.room_id) if locked.room_id else None

        if "priority" in data:
            locked.priority = cls._normalize_priority(data["priority"])

        if "blockRoom" in data:
            new_block = bool(data["blockRoom"])
            if new_block and not room:
                raise ValidationError("Cannot set blockRoom=True on a ticket without a room.")
            locked.blocks_room = new_block
            if new_block and room and locked.status in ACTIVE_TICKET_STATUSES:
                cls._block_room_for_maintenance(room, locked)

        if "status" in data:
            target = str(data["status"]).lower()
            if target not in cls.VALID_STATUSES:
                raise ValidationError(f"Unsupported maintenance ticket status '{data['status']}'.")
            if target != locked.status:
                allowed = MAINTENANCE_STATUS_TRANSITIONS.get(locked.status, set())
                if target not in allowed:
                    raise ValidationError(
                        f"Invalid maintenance status transition from '{locked.status}' to '{target}'."
                    )
                locked.status = target
                now = timezone.now()
                if target == 'in_progress' and not locked.started_at:
                    locked.started_at = now
                elif target == 'completed' and not locked.completed_at:
                    locked.completed_at = now

        if "resolutionNotes" in data:
            locked.resolution_notes = data["resolutionNotes"]
        if "actualCost" in data and data["actualCost"] is not None:
            try:
                cost = Decimal(str(data["actualCost"]))
                if cost < Decimal('0.00'):
                    raise ValidationError("actualCost cannot be negative.")
                locked.actual_cost = cost
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError("Invalid actualCost decimal format.")

        # Handle room release when maintenance finishes or blocking flag cleared
        if room and (
            locked.status in TERMINAL_OR_RESOLVED_STATUSES
            or ("blockRoom" in data and not locked.blocks_room)
        ):
            cls._release_room_if_clear(
                room,
                locked,
                actor=actor,
                restore_available=bool(data.get("restoreAvailable", False)),
            )

        locked.save()
        if old_status != locked.status or old_priority != locked.priority:
            MaintenanceLog.objects.create(
                organization=locked.organization,
                ticket=locked,
                user=actor if actor and getattr(actor, 'is_authenticated', False) else None,
                action="Ticket updated",
                old_status=old_status,
                new_status=locked.status,
                notes=locked.resolution_notes or (f"Priority changed {old_priority} -> {locked.priority}" if old_priority != locked.priority else ""),
            )

        OperationalEventService.emit(
            organization=locked.organization,
            channel='maintenance',
            event_type='MAINTENANCE_TICKET_UPDATED',
            entity_type='MaintenanceTicket',
            entity_id=locked.id,
            payload=serialize_maintenance_ticket(locked),
            property_obj=locked.property,
        )
        return locked
