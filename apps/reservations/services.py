"""
Reservation Service: Atomic transactional booking engine with idempotency,
group booking support, modification re-locking, and row-level concurrency safety.
"""
import uuid
from decimal import Decimal
from datetime import datetime
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError
from common.pms_states import validate_reservation_transition, validate_room_assignable
from .models import Reservation, ReservationRoom
from apps.availability.services import AvailabilityService
from apps.rooms.models import RoomType, Room

_UNSET = object()


def normalize_reservation_source(raw_source: str, fallback: str = None) -> str:
    """Normalize booking source/channel strings against Reservation.SOURCE_CHOICES."""
    if not raw_source or not str(raw_source).strip():
        return fallback
    norm = str(raw_source).strip().upper()
    if norm == 'OTA':
        norm = 'OTA_BOOKING_COM'
    valid_sources = {k for k, _ in Reservation.SOURCE_CHOICES}
    if norm not in valid_sources:
        raise ValidationError({'source': f"Invalid reservation source '{raw_source}'."})
    return norm


class ReservationService:
    @classmethod
    def generate_confirmation_code(cls, property_code):
        short_id = uuid.uuid4().hex[:6].upper()
        date_str = datetime.now().strftime('%Y%m%d')
        return f"RES-{property_code}-{date_str}-{short_id}"

    @classmethod
    def create_reservation(
        cls,
        organization,
        property_obj,
        guest,
        room_type_id,
        check_in_date,
        check_out_date,
        total_adults=1,
        total_children=0,
        source='DIRECT',
        special_requests='',
        idempotency_key=None,
        allocated_room=None,
        room_count=1,
        check_in_time=None,
        check_out_time=None,
    ):
        if room_count < 1:
            raise ValidationError("room_count must be at least 1.")
        if total_adults < 1:
            raise ValidationError("total_adults must be at least 1.")
        if check_out_date <= check_in_date:
            raise ValidationError("Check-out date must be after check-in date.")

        try:
            room_type = RoomType.objects.get(id=room_type_id, property=property_obj, is_active=True)
        except RoomType.DoesNotExist:
            raise ValidationError("Selected room type is invalid or inactive for this property.")

        num_nights = (check_out_date - check_in_date).days
        total_amount = room_type.base_price * num_nights * room_count
        resolved_check_in_time = check_in_time if check_in_time is not None else getattr(property_obj, 'check_in_time', None)
        resolved_check_out_time = check_out_time if check_out_time is not None else getattr(property_obj, 'check_out_time', None)

        with transaction.atomic():
            # 1. Concurrency-safe Idempotency Check inside atomic block
            if idempotency_key:
                existing = (
                    Reservation.objects.select_for_update()
                    .filter(property=property_obj, idempotency_key=idempotency_key)
                    .first()
                )
                if existing:
                    return existing

            # 2. Validate explicit physical room allocation (if provided) under row lock
            if allocated_room is not None:
                locked_room = Room.objects.select_for_update().get(id=allocated_room.id)
                if locked_room.property_id != property_obj.id:
                    raise ValidationError("Allocated room does not belong to the reservation property.")
                if locked_room.room_type_id != room_type.id:
                    raise ValidationError("Allocated room does not match the selected room type.")
                try:
                    validate_room_assignable(locked_room, for_checkin=False)
                except DjangoValidationError as exc:
                    raise ValidationError(exc.message)
                if AvailabilityService.check_physical_room_conflict(locked_room, check_in_date, check_out_date):
                    raise ValidationError(f"Room {locked_room.room_number} is already booked for overlapping dates.")
                allocated_room = locked_room

            # 3. Ensure availability matrix exists and atomically lock requested inventory
            AvailabilityService.ensure_availability_records(property_obj, room_type, check_in_date, check_out_date)
            AvailabilityService.lock_inventory(
                property_id=property_obj.id,
                room_type_id=room_type.id,
                check_in_date=check_in_date,
                check_out_date=check_out_date,
                requested_count=room_count
            )

            code = cls.generate_confirmation_code(property_obj.code)

            reservation = Reservation.objects.create(
                organization=organization,
                property=property_obj,
                confirmation_code=code,
                guest=guest,
                source=source,
                status='CONFIRMED',
                check_in_date=check_in_date,
                check_out_date=check_out_date,
                check_in_time=resolved_check_in_time,
                check_out_time=resolved_check_out_time,
                total_adults=total_adults,
                total_children=total_children,
                total_amount=total_amount,
                paid_amount=Decimal('0.00'),
                currency=property_obj.currency,
                special_requests=special_requests,
                idempotency_key=idempotency_key or ''
            )

            for idx in range(room_count):
                ReservationRoom.objects.create(
                    reservation=reservation,
                    room_type=room_type,
                    allocated_room=allocated_room if idx == 0 else None,
                    nightly_rate=room_type.base_price
                )

        return reservation

    @classmethod
    def modify_reservation(
        cls,
        reservation,
        check_in_date=None,
        check_out_date=None,
        room_type_id=None,
        total_adults=None,
        total_children=None,
        special_requests=None,
        check_in_time=_UNSET,
        check_out_time=_UNSET,
        room_id=_UNSET,
        source=None,
    ):
        """Atomically modify dates, times, room category, room unit, source, or metadata while keeping availability locked cleanly."""
        with transaction.atomic():
            reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
            if reservation.status not in ('PENDING', 'CONFIRMED'):
                raise ValidationError(
                    f"Cannot modify reservation in '{reservation.status}' status."
                )

            new_check_in = check_in_date or reservation.check_in_date
            new_check_out = check_out_date or reservation.check_out_date
            if new_check_out <= new_check_in:
                raise ValidationError("Check-out date must be after check-in date.")

            res_rooms = list(reservation.reservation_rooms.select_related('room_type', 'allocated_room').all())
            room_count = max(1, len(res_rooms))
            old_room_type = res_rooms[0].room_type if res_rooms else None

            if room_type_id:
                try:
                    new_room_type = RoomType.objects.get(
                        id=room_type_id, property_id=reservation.property_id, is_active=True
                    )
                except RoomType.DoesNotExist:
                    raise ValidationError("Selected room type is invalid for this property.")
            else:
                new_room_type = old_room_type

            dates_or_type_changed = (
                new_check_in != reservation.check_in_date
                or new_check_out != reservation.check_out_date
                or (new_room_type and old_room_type and new_room_type.id != old_room_type.id)
            )

            if dates_or_type_changed and old_room_type and new_room_type:
                # 1. Release old inventory cleanly
                AvailabilityService.release_inventory(
                    property_id=reservation.property_id,
                    room_type_id=old_room_type.id,
                    check_in_date=reservation.check_in_date,
                    check_out_date=reservation.check_out_date,
                    requested_count=room_count,
                )
                # 2. Ensure & lock new inventory cleanly (transaction rolls back if sold out)
                AvailabilityService.ensure_availability_records(
                    reservation.property, new_room_type, new_check_in, new_check_out
                )
                AvailabilityService.lock_inventory(
                    property_id=reservation.property_id,
                    room_type_id=new_room_type.id,
                    check_in_date=new_check_in,
                    check_out_date=new_check_out,
                    requested_count=room_count,
                )

                # Clear or re-validate pre-allocated physical rooms
                for rr in res_rooms:
                    if rr.allocated_room_id:
                        conflict = (
                            rr.allocated_room.room_type_id != new_room_type.id
                            or AvailabilityService.check_physical_room_conflict(
                                rr.allocated_room,
                                new_check_in,
                                new_check_out,
                                exclude_reservation_id=reservation.id,
                            )
                        )
                        if conflict:
                            rr.allocated_room = None
                    rr.room_type = new_room_type
                    rr.nightly_rate = new_room_type.base_price
                    rr.save(update_fields=['room_type', 'nightly_rate', 'allocated_room'])

                num_nights = (new_check_out - new_check_in).days
                reservation.check_in_date = new_check_in
                reservation.check_out_date = new_check_out
                reservation.total_amount = new_room_type.base_price * num_nights * room_count

            if room_id is not _UNSET:
                if room_id is None:
                    for rr in res_rooms:
                        if rr.allocated_room_id is not None:
                            rr.allocated_room = None
                            rr.save(update_fields=['allocated_room'])
                else:
                    locked_room = Room.objects.select_for_update().filter(id=room_id, is_active=True).first()
                    if locked_room is None:
                        raise ValidationError({'room_id': 'Selected room is invalid or inactive.'})
                    if locked_room.property_id != reservation.property_id:
                        raise PermissionDenied("Selected room does not belong to the reservation property.")
                    if new_room_type and locked_room.room_type_id != new_room_type.id:
                        raise ValidationError({'room_id': 'Selected room does not match the selected room category.'})
                    try:
                        validate_room_assignable(locked_room, for_checkin=False)
                    except DjangoValidationError as exc:
                        raise ValidationError(exc.message)
                    if AvailabilityService.check_physical_room_conflict(
                        locked_room,
                        new_check_in,
                        new_check_out,
                        exclude_reservation_id=reservation.id,
                    ):
                        raise ValidationError(
                            f"Room {locked_room.room_number} is already booked for overlapping dates."
                        )
                    if res_rooms:
                        res_rooms[0].allocated_room = locked_room
                        res_rooms[0].save(update_fields=['allocated_room'])
                    elif new_room_type:
                        ReservationRoom.objects.create(
                            reservation=reservation,
                            room_type=new_room_type,
                            allocated_room=locked_room,
                            nightly_rate=new_room_type.base_price,
                        )

            if check_in_time is not _UNSET:
                reservation.check_in_time = check_in_time
            if check_out_time is not _UNSET:
                reservation.check_out_time = check_out_time
            if source is not None:
                reservation.source = normalize_reservation_source(source)

            if total_adults is not None:
                if total_adults < 1:
                    raise ValidationError("total_adults must be at least 1.")
                reservation.total_adults = total_adults
            if total_children is not None:
                reservation.total_children = max(0, int(total_children))
            if special_requests is not None:
                reservation.special_requests = special_requests

            reservation.save()

            folio = getattr(reservation, 'folio', None)
            if folio and dates_or_type_changed and folio.status == 'OPEN':
                folio.recalculate_balance()

        return reservation

    @classmethod
    def cancel_reservation(cls, reservation):
        if reservation.status == 'CANCELLED':
            return reservation

        caller_reservation = reservation
        with transaction.atomic():
            reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
            if reservation.status == 'CANCELLED':
                caller_reservation.status = 'CANCELLED'
                return caller_reservation

            try:
                validate_reservation_transition(reservation.status, 'CANCELLED')
            except DjangoValidationError as exc:
                raise ValidationError(exc.message)

            # Release locked inventory back to available pool
            res_rooms = list(reservation.reservation_rooms.all())
            for res_room in res_rooms:
                AvailabilityService.release_inventory(
                    property_id=reservation.property_id,
                    room_type_id=res_room.room_type_id,
                    check_in_date=reservation.check_in_date,
                    check_out_date=reservation.check_out_date,
                    requested_count=1
                )

            reservation.status = 'CANCELLED'
            reservation.save(update_fields=['status', 'updated_at'])

        caller_reservation.status = 'CANCELLED'
        return caller_reservation
