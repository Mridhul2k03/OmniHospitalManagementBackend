"""Housekeeping and Lost & Found domain services with room status synchronization."""
import uuid
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from common.tenancy.access import filter_queryset_by_property_scope, get_authorized_property_ids
from apps.accounts.models import User
from apps.rooms.models import Room
from ..models import HousekeepingTask, HousekeepingTaskType, LostAndFoundItem, MaintenanceTicket
from ..serializers import serialize_housekeeping_task, serialize_lost_found
from .base import require_authorized_property
from .events import OperationalEventService


HOUSEKEEPING_STATUS_TRANSITIONS = {
    'dirty': {'assigned', 'cleaning_started', 'cleaning_completed', 'inspection', 'inspected_passed', 'ready', 'turndown', 'deep_clean'},
    'assigned': {'cleaning_started', 'cleaning_completed', 'inspection', 'inspected_passed', 'ready', 'dirty'},
    'cleaning_started': {'cleaning_completed', 'inspection', 'inspected_passed', 'ready', 'dirty'},
    'cleaning_completed': {'inspection', 'inspected_passed', 'inspected_failed', 'ready'},
    'inspection': {'inspected_passed', 'inspected_failed', 'ready'},
    'inspected_failed': {'assigned', 'cleaning_started', 'dirty'},
    'inspected_passed': {'ready', 'turndown', 'deep_clean'},
    'ready': {'turndown', 'deep_clean'},
    'turndown': {'cleaning_started', 'cleaning_completed', 'inspection', 'inspected_passed', 'ready'},
    'deep_clean': {'cleaning_started', 'cleaning_completed', 'inspection', 'inspected_passed', 'ready'},
}

ACTIVE_MAINT_BLOCKING_STATUSES = (
    'open', 'triaged', 'assigned', 'in_progress',
    'on_hold', 'waiting_parts', 'waiting_vendor',
)


class HousekeepingService:
    """Authoritative Housekeeping task, staff assignment, & Room readiness synchronization."""

    TASK_TO_ROOM_STATUS = {
        'dirty': 'DIRTY',
        'assigned': 'DIRTY',
        'cleaning_started': 'CLEANING',
        'cleaning_completed': 'INSPECTION',
        'inspection': 'INSPECTION',
        'inspected_passed': 'AVAILABLE',
        'ready': 'AVAILABLE',
        'inspected_failed': 'DIRTY',
    }

    VALID_STATUSES = {c[0] for c in HousekeepingTask.STATUS_CHOICES}
    VALID_PRIORITIES = {c[0] for c in HousekeepingTask.PRIORITY_CHOICES}

    @classmethod
    def _validate_staff_for_property(cls, organization, property_obj, user_id):
        try:
            parsed_id = uuid.UUID(str(user_id))
        except (ValueError, TypeError):
            raise ValidationError("Invalid staff user ID.")
        staff = User.objects.filter(organization=organization, id=parsed_id, is_active=True).first()
        if not staff:
            raise ValidationError("Selected housekeeping staff user does not exist in this organization.")
        if property_obj is not None:
            allowed_ids = get_authorized_property_ids(staff, organization)
            if allowed_ids is not None and property_obj.id not in allowed_ids:
                raise PermissionDenied("Assigned housekeeping staff does not have access to this property.")
        return staff

    @classmethod
    @transaction.atomic
    def create_task(cls, organization, user, data, request=None):
        room_id = data.get("roomId")
        room_number = data.get("roomNumber")
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)

        room_qs = filter_queryset_by_property_scope(
            Room.objects.select_related('property'),
            user,
            property_field='property',
        ).filter(property__organization=organization)
        if data.get("propertyId") and prop:
            room_qs = room_qs.filter(property=prop)

        room = None
        if room_id:
            try:
                room = room_qs.filter(id=uuid.UUID(str(room_id))).first()
            except (ValueError, TypeError):
                room = None
        elif room_number:
            room = room_qs.filter(room_number=room_number).first()

        if not room:
            raise ValidationError("Valid authorized roomId or roomNumber is required.")

        priority = str(data.get("priority", "medium")).lower()
        if priority not in cls.VALID_PRIORITIES:
            raise ValidationError(f"Unsupported housekeeping priority '{priority}'.")

        initial_status = str(data.get("status", "dirty")).lower()
        if initial_status not in cls.VALID_STATUSES:
            raise ValidationError(f"Unsupported housekeeping status '{initial_status}'.")

        assigned_to = None
        if data.get("assignedToId"):
            assigned_to = cls._validate_staff_for_property(organization, room.property, data["assignedToId"])
            if initial_status == 'dirty':
                initial_status = 'assigned'

        task_code = (data.get("taskType") or "turnover").lower()[:32]
        task_type, _ = HousekeepingTaskType.objects.get_or_create(
            organization=organization,
            code=task_code,
            defaults={"name": task_code.replace("_", " ").title(), "property": room.property},
        )
        default_checklist = data.get("checklist") or [
            {"id": "c1", "task": "Strip bed linens & replace with fresh 400TC cotton", "completed": False},
            {"id": "c2", "task": "Disinfect bathroom vanities & restock amenities", "completed": False},
            {"id": "c3", "task": "Vacuum floors & inspect climate thermostat", "completed": False},
            {"id": "c4", "task": "Restock complimentary mineral water & coffee pods", "completed": False},
        ]

        task = HousekeepingTask.objects.create(
            organization=organization,
            property=room.property,
            room=room,
            task_type=task_type,
            status=initial_status,
            priority=priority,
            assigned_to=assigned_to,
            checklist=default_checklist,
            started_at=timezone.now(),
            room_status_before=room.status,
        )
        OperationalEventService.emit(
            organization=organization,
            channel='housekeeping',
            event_type='HOUSEKEEPING_TASK_CREATED',
            entity_type='HousekeepingTask',
            entity_id=task.id,
            payload=serialize_housekeeping_task(task),
            property_obj=room.property,
        )
        return task

    @classmethod
    @transaction.atomic
    def assign_staff(cls, task, staff_user_id, priority=None, actor=None):
        locked = HousekeepingTask.objects.select_for_update().select_related('room__property', 'property').get(pk=task.pk)
        prop = locked.property or (locked.room.property if locked.room_id else None)
        staff = cls._validate_staff_for_property(locked.organization, prop, staff_user_id)

        locked.assigned_to = staff
        if locked.status == 'dirty':
            locked.status = 'assigned'
        if priority is not None:
            prio_val = str(priority).lower()
            if prio_val not in cls.VALID_PRIORITIES:
                raise ValidationError(f"Unsupported housekeeping priority '{priority}'.")
            locked.priority = prio_val
        locked.save()

        payload = serialize_housekeeping_task(locked)
        OperationalEventService.emit(
            organization=locked.organization,
            channel='housekeeping',
            event_type='HOUSEKEEPING_TASK_ASSIGNED',
            entity_type='HousekeepingTask',
            entity_id=locked.id,
            payload=payload,
            property_obj=prop,
        )
        emit_audit_event(
            action='HOUSEKEEPING_TASK_ASSIGNED',
            resource_type='HousekeepingTask',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={'assigned_to': str(staff.id), 'room_id': str(locked.room_id)},
        )
        return locked

    @classmethod
    @transaction.atomic
    def update_task_status(cls, task, new_status=None, notes=None, checklist=None, priority=None, actor=None):
        task = HousekeepingTask.objects.select_for_update().select_related('room__property', 'property').get(pk=task.pk)

        if priority is not None:
            prio_val = str(priority).lower()
            if prio_val not in cls.VALID_PRIORITIES:
                raise ValidationError(f"Unsupported housekeeping priority '{priority}'.")
            task.priority = prio_val

        if new_status:
            target = str(new_status).lower()
            if target not in cls.VALID_STATUSES:
                raise ValidationError(f"Unsupported housekeeping task status '{new_status}'.")
            if target != task.status:
                allowed = HOUSEKEEPING_STATUS_TRANSITIONS.get(task.status, set())
                if target not in allowed:
                    raise ValidationError(
                        f"Invalid housekeeping status transition from '{task.status}' to '{target}'."
                    )
                task.status = target
                now = timezone.now()
                if target == 'cleaning_started' and not task.started_at:
                    task.started_at = now
                elif target in ('cleaning_completed', 'inspected_passed', 'ready') and not task.completed_at:
                    task.completed_at = now
                if target in ('inspected_passed', 'inspected_failed'):
                    task.inspected_at = now
                    if actor and getattr(actor, 'is_authenticated', False):
                        task.inspected_by = actor

        if notes is not None:
            task.inspection_notes = notes
        if isinstance(checklist, list):
            task.checklist = checklist
        elif isinstance(checklist, dict) and isinstance(task.checklist, list):
            for item in task.checklist:
                if item.get('id') in checklist:
                    item['completed'] = bool(checklist[item['id']])

        mapped_room_status = cls.TASK_TO_ROOM_STATUS.get(task.status)
        prop = task.property or (task.room.property if task.room_id else None)
        if mapped_room_status and task.room_id:
            room = Room.objects.select_for_update().get(pk=task.room_id)
            if mapped_room_status == 'AVAILABLE':
                has_blocking_maint = MaintenanceTicket.objects.filter(
                    room=room,
                    blocks_room=True,
                    status__in=ACTIVE_MAINT_BLOCKING_STATUSES,
                ).exists()
                if room.status in ('OUT_OF_ORDER', 'MAINTENANCE', 'BLOCKED') or has_blocking_maint:
                    raise ValidationError(
                        f"Room {room.room_number} cannot be marked ready/AVAILABLE while under maintenance or out of service."
                    )
            if room.status != 'OCCUPIED':
                task.room_status_before = room.status
                room.status = mapped_room_status
                room.save(update_fields=['status'])
                task.room_status_after = mapped_room_status

        task.save()
        OperationalEventService.emit(
            organization=task.organization,
            channel='housekeeping',
            event_type='HOUSEKEEPING_TASK_UPDATED',
            entity_type='HousekeepingTask',
            entity_id=task.id,
            payload=serialize_housekeeping_task(task),
            property_obj=prop,
        )
        return task


class LostAndFoundService:
    """Service managing lost & found intake, verification, and release workflows."""

    VALID_CATEGORIES = {c[0] for c in LostAndFoundItem.CATEGORY_CHOICES}
    VALID_CLAIM_TARGET_STATUSES = {'claimed', 'returned', 'shipped'}

    @classmethod
    @transaction.atomic
    def create_item(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        room = None
        if data.get("roomId") or data.get("roomNumber"):
            room_qs = filter_queryset_by_property_scope(
                Room.objects.select_related('property'),
                user,
                property_field='property',
            ).filter(property__organization=organization)
            if prop:
                room_qs = room_qs.filter(property=prop)
            if data.get("roomId"):
                try:
                    room = room_qs.filter(id=uuid.UUID(str(data["roomId"]))).first()
                except (ValueError, TypeError):
                    room = None
            elif data.get("roomNumber"):
                room = room_qs.filter(room_number=data["roomNumber"]).first()
            if not room:
                raise ValidationError("Specified room not found in your authorized property.")
            prop = prop or room.property

        category = (data.get("category") or "other").lower()
        if category not in cls.VALID_CATEGORIES:
            category = "other"

        item = LostAndFoundItem.objects.create(
            organization=organization,
            property=prop,
            room=room,
            item_id=f"LF-{uuid.uuid4().hex[:6].upper()}",
            description=data.get("itemDescription") or data.get("description", "Found Item"),
            category=category,
            location_found=data.get("locationFound") or data.get("foundLocation", "Lobby"),
            storage_location=data.get("storageLocation", ""),
            notes=data.get("notes", ""),
            found_by=user if user and getattr(user, 'is_authenticated', False) else None,
            status="found",
        )
        OperationalEventService.emit(
            organization=organization,
            channel='housekeeping',
            event_type='LOST_AND_FOUND_LOGGED',
            entity_type='LostAndFoundItem',
            entity_id=item.id,
            payload=serialize_lost_found(item),
            property_obj=prop,
        )
        return item

    @classmethod
    @transaction.atomic
    def claim_item(cls, item, data, actor=None):
        locked = LostAndFoundItem.objects.select_for_update().get(pk=item.pk)
        if locked.status not in ('found', 'claimed'):
            raise ValidationError(f"Cannot claim lost and found item with status '{locked.status}'.")
        if locked.status == 'claimed' and data.get("status", "claimed") == 'claimed':
            raise ValidationError("This lost and found item has already been claimed.")

        target_status = str(data.get("status", "claimed")).lower()
        if target_status not in cls.VALID_CLAIM_TARGET_STATUSES:
            raise ValidationError(f"Invalid claim status '{target_status}'.")

        locked.status = target_status
        locked.claimed_guest_name = data.get("claimantName", locked.claimed_guest_name or "Verified Guest")
        locked.claimed_guest_contact = data.get("claimantContact", locked.claimed_guest_contact or "")
        locked.verified_by = actor if actor and getattr(actor, 'is_authenticated', False) else locked.verified_by
        locked.claimed_at = locked.claimed_at or timezone.now()
        if "notes" in data:
            locked.notes = data["notes"]
        locked.save(update_fields=[
            'status', 'claimed_guest_name', 'claimed_guest_contact',
            'verified_by', 'claimed_at', 'notes', 'updated_at',
        ])

        emit_audit_event(
            action='LOST_AND_FOUND_CLAIMED',
            resource_type='LostAndFoundItem',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={'item_id': locked.item_id, 'status': locked.status, 'claimant': locked.claimed_guest_name},
        )
        OperationalEventService.emit(
            organization=locked.organization,
            channel='housekeeping',
            event_type='LOST_AND_FOUND_CLAIMED',
            entity_type='LostAndFoundItem',
            entity_id=locked.id,
            payload=serialize_lost_found(locked),
            property_obj=locked.property,
        )
        return locked
