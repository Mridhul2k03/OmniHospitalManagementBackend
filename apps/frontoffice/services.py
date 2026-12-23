"""
Front Office operational services: Check-in, Check-out, Room Transfers.
Enforces centralized PMS state transitions, row locking, and housekeeping handoff.
"""
from datetime import datetime, timezone
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone as dj_timezone
from rest_framework.exceptions import ValidationError
from common.pms_states import validate_reservation_transition, validate_room_transition, validate_room_assignable
from .models import StayLog
from apps.availability.services import AvailabilityService
from apps.billing.services import FolioService
from apps.reservations.models import Reservation
from apps.rooms.models import Room


def _create_turnover_housekeeping_task(organization, room):
    """Ensure a dirty turnover HousekeepingTask is queued when a room becomes DIRTY."""
    from apps.operations.models import HousekeepingTask, HousekeepingTaskType

    task_type, _ = HousekeepingTaskType.objects.get_or_create(
        organization=organization,
        code='turnover',
        defaults={'name': 'Checkout Turnover Clean'},
    )
    has_open = HousekeepingTask.objects.filter(
        organization=organization,
        room=room,
        status__in=('dirty', 'assigned', 'cleaning_started', 'cleaning_completed', 'inspection'),
    ).exists()
    if not has_open:
        task = HousekeepingTask.objects.create(
            organization=organization,
            property=room.property,
            room=room,
            task_type=task_type,
            status='dirty',
            priority='high',
            checklist=[
                {'id': 'c1', 'task': 'Strip bed linens & replace with fresh sheets', 'completed': False},
                {'id': 'c2', 'task': 'Sanitize bathroom & restock amenities', 'completed': False},
                {'id': 'c3', 'task': 'Vacuum, inspect minibar & thermostat', 'completed': False},
            ],
            room_status_before=room.status,
            room_status_after='DIRTY',
        )
        from apps.operations.services.events import OperationalEventService
        from apps.operations.serializers import serialize_housekeeping_task
        OperationalEventService.emit(
            organization=organization,
            channel='housekeeping',
            event_type='HOUSEKEEPING_TASK_CREATED',
            entity_type='HousekeepingTask',
            entity_id=task.id,
            payload=serialize_housekeeping_task(task),
            property_obj=room.property,
        )


class FrontOfficeService:
    @classmethod
    def check_in(cls, reservation, room, checked_in_by=None, is_id_verified=False, signature_url='', key_cards_issued=1):
        caller_reservation = reservation
        caller_room = room
        with transaction.atomic():
            reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
            room = Room.objects.select_for_update().get(pk=room.pk)

            try:
                validate_reservation_transition(reservation.status, 'IN_HOUSE')
            except DjangoValidationError as exc:
                raise ValidationError(exc.message)

            if reservation.status not in ('CONFIRMED', 'PENDING'):
                raise ValidationError(f"Reservation cannot be checked in. Current status: {reservation.status}")

            if room.property_id != reservation.property_id:
                raise ValidationError("Selected room does not belong to the reservation's property.")

            try:
                validate_room_assignable(room, for_checkin=True)
            except DjangoValidationError as exc:
                raise ValidationError(exc.message)

            if StayLog.objects.filter(room=room, check_out_time__isnull=True).exclude(reservation=reservation).exists():
                raise ValidationError(f"Room {room.room_number} is already occupied by another active stay.")

            # Update Room status to OCCUPIED
            room.status = 'OCCUPIED'
            room.save(update_fields=['status'])

            # Update Reservation status to IN_HOUSE
            reservation.status = 'IN_HOUSE'
            reservation.save(update_fields=['status', 'updated_at'])

            # Assign physical room to ReservationRoom
            res_room = reservation.reservation_rooms.first()
            if res_room:
                res_room.allocated_room = room
                res_room.save(update_fields=['allocated_room'])

            # Initialize / ensure primary Folio exists
            FolioService.get_or_create_folio(reservation)

            # Record StayLog
            stay_log, _ = StayLog.objects.get_or_create(
                reservation=reservation,
                defaults={
                    'organization': reservation.organization,
                    'property': reservation.property,
                    'guest': reservation.guest,
                    'room': room,
                    'is_id_verified': is_id_verified,
                    'signature_url': signature_url,
                    'key_cards_issued': key_cards_issued,
                    'checked_in_by': checked_in_by
                }
            )

            from apps.operations.services.events import OperationalEventService
            OperationalEventService.emit(
                organization=reservation.organization,
                channel='room_status',
                event_type='ROOM_STATUS_CHANGED',
                entity_type='Room',
                entity_id=room.id,
                payload={
                    'roomId': str(room.id),
                    'roomNumber': room.room_number,
                    'propertyId': str(room.property_id),
                    'status': room.status,
                    'reason': 'Guest check-in',
                },
                property_obj=room.property,
            )
            OperationalEventService.emit(
                organization=reservation.organization,
                channel='frontdesk',
                event_type='GUEST_CHECKED_IN',
                entity_type='StayLog',
                entity_id=stay_log.id,
                payload={
                    'stayLogId': str(stay_log.id),
                    'reservationId': str(reservation.id),
                    'confirmationCode': reservation.confirmation_code,
                    'roomId': str(room.id),
                    'roomNumber': room.room_number,
                    'propertyId': str(reservation.property_id),
                    'status': reservation.status,
                },
                property_obj=reservation.property,
            )
            OperationalEventService.emit(
                organization=reservation.organization,
                channel='executive',
                event_type='EXECUTIVE_METRICS_CHANGED',
                entity_type='Property',
                entity_id=reservation.property_id,
                payload={'trigger': 'GUEST_CHECKED_IN', 'propertyId': str(reservation.property_id)},
                property_obj=reservation.property,
            )

        caller_reservation.status = reservation.status
        caller_room.status = room.status
        return stay_log

    @classmethod
    def check_out(cls, reservation, checked_out_by=None):
        caller_reservation = reservation
        with transaction.atomic():
            reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
            try:
                validate_reservation_transition(reservation.status, 'CHECKED_OUT')
            except DjangoValidationError:
                raise ValidationError(f"Cannot check out reservation with status {reservation.status}. Must be IN_HOUSE.")

            if reservation.status != 'IN_HOUSE':
                raise ValidationError(f"Cannot check out reservation with status {reservation.status}. Must be IN_HOUSE.")

            # Authoritative Folio Balance Validation
            folio = getattr(reservation, 'folio', None)
            if folio:
                folio.recalculate_balance()
                if folio.balance > 0:
                    raise ValidationError(
                        f"Settlement required before check-out. Outstanding balance: {folio.balance} {folio.currency}."
                    )

            stay_log = StayLog.objects.select_for_update().filter(reservation=reservation).first()
            room = Room.objects.select_for_update().get(pk=stay_log.room_id) if (stay_log and stay_log.room_id) else None

            if folio:
                FolioService.close_folio(folio)

            reservation.status = 'CHECKED_OUT'
            reservation.save(update_fields=['status', 'updated_at'])

            release_start = max(dj_timezone.localdate(), reservation.check_in_date)
            if release_start < reservation.check_out_date:
                from collections import Counter
                rt_counts = Counter(reservation.reservation_rooms.values_list('room_type_id', flat=True))
                for rt_id, cnt in rt_counts.items():
                    AvailabilityService.release_inventory(
                        reservation.property_id,
                        rt_id,
                        release_start,
                        reservation.check_out_date,
                        requested_count=cnt,
                    )

            if room:
                validate_room_transition(room.status, 'DIRTY')
                room.status = 'DIRTY'
                room.save(update_fields=['status'])
                _create_turnover_housekeeping_task(reservation.organization, room)

            if stay_log:
                stay_log.check_out_time = datetime.now(timezone.utc)
                stay_log.checked_out_by = checked_out_by
                stay_log.save(update_fields=['check_out_time', 'checked_out_by', 'updated_at'])

            from apps.operations.services.events import OperationalEventService
            if room:
                OperationalEventService.emit(
                    organization=reservation.organization,
                    channel='room_status',
                    event_type='ROOM_STATUS_CHANGED',
                    entity_type='Room',
                    entity_id=room.id,
                    payload={
                        'roomId': str(room.id),
                        'roomNumber': room.room_number,
                        'propertyId': str(room.property_id),
                        'status': room.status,
                        'reason': 'Guest check-out',
                    },
                    property_obj=room.property,
                )
            OperationalEventService.emit(
                organization=reservation.organization,
                channel='frontdesk',
                event_type='GUEST_CHECKED_OUT',
                entity_type='Reservation',
                entity_id=reservation.id,
                payload={
                    'reservationId': str(reservation.id),
                    'confirmationCode': reservation.confirmation_code,
                    'roomId': str(room.id) if room else None,
                    'roomNumber': room.room_number if room else None,
                    'propertyId': str(reservation.property_id),
                    'status': reservation.status,
                },
                property_obj=reservation.property,
            )
            OperationalEventService.emit(
                organization=reservation.organization,
                channel='executive',
                event_type='EXECUTIVE_METRICS_CHANGED',
                entity_type='Property',
                entity_id=reservation.property_id,
                payload={'trigger': 'GUEST_CHECKED_OUT', 'propertyId': str(reservation.property_id)},
                property_obj=reservation.property,
            )

        caller_reservation.status = reservation.status
        return stay_log

    @classmethod
    def transfer_room(cls, reservation, new_room):
        caller_new_room = new_room
        with transaction.atomic():
            reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
            if reservation.status != 'IN_HOUSE':
                raise ValidationError("Room transfer is only allowed for in-house guests.")

            new_room = Room.objects.select_for_update().get(pk=new_room.pk)
            if new_room.property_id != reservation.property_id:
                raise ValidationError("Target room must belong to the same property.")
            try:
                validate_room_assignable(new_room, for_checkin=True)
            except DjangoValidationError as exc:
                raise ValidationError(exc.message)
            if StayLog.objects.filter(room=new_room, check_out_time__isnull=True).exists():
                raise ValidationError(f"Target Room {new_room.room_number} has an active stay.")

            stay_log = StayLog.objects.select_for_update().filter(reservation=reservation).first()
            old_room = Room.objects.select_for_update().get(pk=stay_log.room_id) if (stay_log and stay_log.room_id) else None

            if old_room and old_room.id != new_room.id:
                old_room.status = 'DIRTY'
                old_room.save(update_fields=['status'])
                _create_turnover_housekeeping_task(reservation.organization, old_room)

            new_room.status = 'OCCUPIED'
            new_room.save(update_fields=['status'])

            res_room = reservation.reservation_rooms.first()
            if res_room:
                res_room.allocated_room = new_room
                res_room.save(update_fields=['allocated_room'])

            if stay_log:
                stay_log.room = new_room
                stay_log.save(update_fields=['room', 'updated_at'])

            from apps.operations.services.events import OperationalEventService
            if old_room and old_room.id != new_room.id:
                OperationalEventService.emit(
                    organization=reservation.organization,
                    channel='room_status',
                    event_type='ROOM_STATUS_CHANGED',
                    entity_type='Room',
                    entity_id=old_room.id,
                    payload={
                        'roomId': str(old_room.id),
                        'roomNumber': old_room.room_number,
                        'propertyId': str(old_room.property_id),
                        'status': old_room.status,
                        'reason': 'Room transfer source',
                    },
                    property_obj=old_room.property,
                )
            OperationalEventService.emit(
                organization=reservation.organization,
                channel='room_status',
                event_type='ROOM_STATUS_CHANGED',
                entity_type='Room',
                entity_id=new_room.id,
                payload={
                    'roomId': str(new_room.id),
                    'roomNumber': new_room.room_number,
                    'propertyId': str(new_room.property_id),
                    'status': new_room.status,
                    'reason': 'Room transfer target',
                },
                property_obj=new_room.property,
            )
            OperationalEventService.emit(
                organization=reservation.organization,
                channel='frontdesk',
                event_type='ROOM_TRANSFERRED',
                entity_type='Reservation',
                entity_id=reservation.id,
                payload={
                    'reservationId': str(reservation.id),
                    'sourceRoomId': str(old_room.id) if old_room else None,
                    'targetRoomId': str(new_room.id),
                    'propertyId': str(reservation.property_id),
                },
                property_obj=reservation.property,
            )

        caller_new_room.status = new_room.status
        return stay_log
