"""Security Gate Log & Cloakroom Luggage domain services."""
import uuid
from datetime import datetime, timezone as dt_timezone
from django.db import IntegrityError, transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from ..models import CloakroomSection, CloakroomSlot, CloakroomTicket, SecurityGateLog
from ..serializers import (
    serialize_cloakroom_section,
    serialize_cloakroom_slot,
    serialize_cloakroom_ticket,
    serialize_gate_log,
)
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


class CloakroomSectionService:
    """Service managing dynamic cloakroom sections and numbered physical slots."""

    VALID_CATEGORIES = {c[0] for c in CloakroomSection.CATEGORY_CHOICES}
    MANUAL_SLOT_STATUSES = {'available', 'maintenance'}

    @classmethod
    @transaction.atomic
    def create_section(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for cloakroom section.")

        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("Section name is required.")
        if len(name) > 120:
            raise ValidationError("Section name must be at most 120 characters.")

        code = str(data.get("code") or "").strip().upper()
        if not code:
            raise ValidationError("Section code is required.")
        if len(code) > 20:
            raise ValidationError("Section code must be at most 20 characters.")

        category = str(data.get("category") or "general").strip().lower()
        if category not in cls.VALID_CATEGORIES:
            raise ValidationError(f"Unsupported cloakroom category '{category}'.")

        try:
            slot_count = int(data.get("slotCount", 1))
            start_number = int(data.get("startNumber", 1))
        except (ValueError, TypeError):
            raise ValidationError("slotCount and startNumber must be integers.")

        if slot_count < 1 or slot_count > 100:
            raise ValidationError("slotCount must be between 1 and 100.")
        if start_number < 1:
            raise ValidationError("startNumber must be at least 1.")

        if CloakroomSection.all_objects.filter(property=prop, code=code).exists():
            raise ValidationError(f"Section code '{code}' already exists for property {prop.name}.")

        slot_numbers = [f"{code}-{n:02d}" for n in range(start_number, start_number + slot_count)]
        existing_slots = list(
            CloakroomSlot.all_objects.filter(property=prop, slot_number__in=slot_numbers)
            .values_list('slot_number', flat=True)
        )
        if existing_slots:
            raise ValidationError(
                f"Slot number(s) already exist in property {prop.name}: {', '.join(existing_slots[:5])}."
            )

        try:
            section = CloakroomSection.objects.create(
                organization=organization,
                property=prop,
                name=name,
                code=code,
                category=category,
                description=str(data.get("description") or ""),
            )
            slots = [
                CloakroomSlot(
                    organization=organization,
                    property=prop,
                    section=section,
                    slot_number=s_num,
                    status='available',
                )
                for s_num in slot_numbers
            ]
            CloakroomSlot.objects.bulk_create(slots)
        except IntegrityError:
            raise ValidationError(f"Duplicate section code '{code}' or slot numbers for property {prop.name}.")

        emit_audit_event(
            action='CLOAKROOM_SECTION_CREATED',
            resource_type='CloakroomSection',
            resource_id=section.id,
            actor=user,
            organization=organization,
            metadata={'code': section.code, 'slot_count': slot_count, 'property_id': str(prop.id)},
        )
        OperationalEventService.emit(
            organization=organization,
            channel='security',
            event_type='CLOAKROOM_SECTION_CREATED',
            entity_type='CloakroomSection',
            entity_id=section.id,
            payload=serialize_cloakroom_section(section),
            property_obj=prop,
        )
        return section

    @classmethod
    @transaction.atomic
    def delete_section(cls, section, actor=None):
        locked = CloakroomSection.objects.select_for_update().select_related('property').get(pk=section.pk)
        slots = list(CloakroomSlot.objects.select_for_update().filter(section=locked))
        if any(s.status == 'occupied' for s in slots):
            raise ValidationError(f"Cannot delete section '{locked.name}' while one or more slots are occupied.")

        org = locked.organization
        prop = locked.property
        sec_id = locked.id
        sec_code = locked.code
        locked.delete()

        emit_audit_event(
            action='CLOAKROOM_SECTION_DELETED',
            resource_type='CloakroomSection',
            resource_id=sec_id,
            actor=actor,
            organization=org,
            metadata={'code': sec_code, 'property_id': str(prop.id)},
        )

    @classmethod
    @transaction.atomic
    def create_slot(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for cloakroom slot.")

        raw_section_id = data.get("sectionId") or data.get("section_id")
        if not raw_section_id:
            raise ValidationError("sectionId is required.")
        try:
            section_uuid = uuid.UUID(str(raw_section_id))
        except (ValueError, TypeError):
            raise ValidationError("Invalid sectionId format.")

        section = CloakroomSection.all_objects.filter(id=section_uuid).first()
        if not section:
            raise ValidationError("Cloakroom section not found.")
        if section.organization_id != organization.id or section.property_id != prop.id:
            raise PermissionDenied("Cloakroom section does not belong to the selected property.")

        slot_number = str(data.get("slotNumber") or data.get("slot_number") or "").strip().upper()
        if not slot_number:
            raise ValidationError("slotNumber is required.")
        if len(slot_number) > 32:
            raise ValidationError("slotNumber must be at most 32 characters.")

        slot_status = str(data.get("status") or "available").strip().lower()
        if slot_status not in cls.MANUAL_SLOT_STATUSES:
            raise ValidationError(f"Initial slot status must be one of {sorted(cls.MANUAL_SLOT_STATUSES)}.")

        if CloakroomSlot.all_objects.filter(property=prop, slot_number=slot_number).exists():
            raise ValidationError(f"Slot number '{slot_number}' already exists for property {prop.name}.")

        try:
            slot = CloakroomSlot.objects.create(
                organization=organization,
                property=prop,
                section=section,
                slot_number=slot_number,
                status=slot_status,
                notes=str(data.get("notes") or ""),
            )
        except IntegrityError:
            raise ValidationError(f"Slot number '{slot_number}' already exists for property {prop.name}.")

        emit_audit_event(
            action='CLOAKROOM_SLOT_CREATED',
            resource_type='CloakroomSlot',
            resource_id=slot.id,
            actor=user,
            organization=organization,
            metadata={'slot_number': slot.slot_number, 'section_id': str(section.id)},
        )
        OperationalEventService.emit(
            organization=organization,
            channel='security',
            event_type='CLOAKROOM_SLOT_CREATED',
            entity_type='CloakroomSlot',
            entity_id=slot.id,
            payload=serialize_cloakroom_slot(slot),
            property_obj=prop,
        )
        return slot

    @classmethod
    @transaction.atomic
    def update_slot_status(cls, slot, new_status=None, notes=None, actor=None):
        locked = CloakroomSlot.objects.select_for_update().select_related('section', 'property').get(pk=slot.pk)

        if new_status is not None:
            target = str(new_status).strip().lower()
            if locked.status == 'occupied' and target != 'occupied':
                raise ValidationError(
                    f"Cannot change status of occupied slot '{locked.slot_number}' directly; release the active ticket first."
                )
            if target not in cls.MANUAL_SLOT_STATUSES:
                raise ValidationError(
                    f"Invalid slot status '{new_status}'. Allowed transitions: available <-> maintenance."
                )
            locked.status = target

        if notes is not None:
            locked.notes = str(notes)

        locked.save()
        emit_audit_event(
            action='CLOAKROOM_SLOT_UPDATED',
            resource_type='CloakroomSlot',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={'slot_number': locked.slot_number, 'status': locked.status},
        )
        OperationalEventService.emit(
            organization=locked.organization,
            channel='security',
            event_type='CLOAKROOM_SLOT_UPDATED',
            entity_type='CloakroomSlot',
            entity_id=locked.id,
            payload=serialize_cloakroom_slot(locked),
            property_obj=locked.property,
        )
        return locked

    @classmethod
    @transaction.atomic
    def delete_slot(cls, slot, actor=None):
        locked = CloakroomSlot.objects.select_for_update().select_related('property').get(pk=slot.pk)
        if locked.status == 'occupied':
            raise ValidationError(f"Cannot delete occupied slot '{locked.slot_number}'.")

        org = locked.organization
        prop = locked.property
        slot_id = locked.id
        slot_num = locked.slot_number
        locked.delete()

        emit_audit_event(
            action='CLOAKROOM_SLOT_DELETED',
            resource_type='CloakroomSlot',
            resource_id=slot_id,
            actor=actor,
            organization=org,
            metadata={'slot_number': slot_num, 'property_id': str(prop.id)},
        )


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

        slot = None
        raw_slot_id = data.get("slotId") or data.get("slot_id")
        if raw_slot_id:
            try:
                slot_uuid = uuid.UUID(str(raw_slot_id))
            except (ValueError, TypeError):
                raise ValidationError("Invalid slotId format.")
            slot = (
                CloakroomSlot.all_objects.select_for_update()
                .select_related('section', 'property')
                .filter(id=slot_uuid)
                .first()
            )
            if not slot:
                raise ValidationError("Cloakroom slot not found.")
            if slot.organization_id != organization.id or slot.property_id != prop.id:
                raise PermissionDenied("Cloakroom slot does not belong to the selected property.")
            if slot.status != 'available':
                raise ValidationError(
                    f"Cloakroom slot {slot.slot_number} is currently '{slot.status}' and unavailable."
                )
            slot.status = 'occupied'
            slot.save(update_fields=['status', 'updated_at'])

        storage_loc = str(data.get("storageRackLocation") or "").strip()
        if not storage_loc and slot is not None:
            storage_loc = f"{slot.slot_number} ({slot.section.name})"

        ticket = CloakroomTicket.objects.create(
            organization=organization,
            property=prop,
            slot=slot,
            ticket_number=data.get("ticketNumber") or f"CLOAK-{uuid.uuid4().hex[:5].upper()}",
            owner_name=data.get("ownerName", "Guest"),
            room_number=data.get("roomNumber", ""),
            contact_phone=data.get("contactPhone", ""),
            item_count=item_count,
            item_descriptions=data.get("itemDescriptions", ""),
            storage_rack_location=storage_loc,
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
            metadata={
                'ticket_number': ticket.ticket_number,
                'property_id': str(prop.id),
                'slot_id': str(slot.id) if slot else None,
            },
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
        locked = CloakroomTicket.objects.select_for_update().select_related('property', 'slot').get(pk=ticket.pk)
        if locked.status != 'stored':
            raise ValidationError(f"Cloakroom ticket {locked.ticket_number} has already been {locked.status}.")

        locked.status = "released"
        locked.released_at_display = datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M")
        locked.released_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
        if notes is not None:
            locked.notes = notes
        locked.save(update_fields=['status', 'released_at_display', 'released_by', 'notes', 'updated_at'])

        if locked.slot_id:
            slot = CloakroomSlot.objects.select_for_update().filter(pk=locked.slot_id).first()
            if slot and slot.status == 'occupied':
                slot.status = 'available'
                slot.save(update_fields=['status', 'updated_at'])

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
