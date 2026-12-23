"""
Availability Service: Concurrency-safe inventory checking and atomic row-level locking.
"""
from datetime import timedelta
from django.db import transaction
from django.db.models import F, Value
from django.db.models.functions import Greatest, Least
from rest_framework.exceptions import ValidationError
from .models import RoomAvailability
from apps.rooms.models import Room

_UNAVAILABLE_ROOM_STATUSES = ('OUT_OF_ORDER', 'BLOCKED', 'MAINTENANCE')
_BLOCKING_MAINTENANCE_STATUSES = (
    'open', 'triaged', 'assigned', 'in_progress',
    'on_hold', 'waiting_parts', 'waiting_vendor',
)


class AvailabilityService:
    @classmethod
    def get_date_range(cls, start_date, end_date):
        """Generates date list from start_date up to (but not including) end_date."""
        current = start_date
        while current < end_date:
            yield current
            current += timedelta(days=1)

    @classmethod
    def ensure_availability_records(cls, property_obj, room_type, start_date, end_date):
        """
        Initializes availability records for a date range if not already populated,
        and synchronizes `total_rooms` / `available_rooms` if rooms were added or deactivated.
        """
        total_active_rooms = (
            Room.objects.filter(
                property=property_obj,
                room_type=room_type,
                is_active=True,
            )
            .exclude(status__in=_UNAVAILABLE_ROOM_STATUSES)
            .count()
        )

        for d in cls.get_date_range(start_date, end_date):
            rec, created = RoomAvailability.objects.get_or_create(
                property=property_obj,
                room_type=room_type,
                date=d,
                defaults={
                    'total_rooms': total_active_rooms,
                    'available_rooms': total_active_rooms,
                    'locked_rooms': 0,
                }
            )
            if not created and rec.total_rooms != total_active_rooms:
                delta = total_active_rooms - rec.total_rooms
                rec.total_rooms = total_active_rooms
                rec.available_rooms = max(0, min(total_active_rooms, rec.available_rooms + delta))
                rec.save(update_fields=['total_rooms', 'available_rooms'])

    @classmethod
    def check_availability(cls, property_id, room_type_id, check_in_date, check_out_date, requested_count=1):
        """
        Read-only validation verifying `requested_count` rooms are continuously available
        for every night of the stay. Never mutates database state.
        """
        if requested_count < 1:
            raise ValidationError("Requested room count must be at least 1.")
        nights = list(cls.get_date_range(check_in_date, check_out_date))
        if not nights:
            raise ValidationError("Check-out date must be strictly after check-in date.")

        live_total = (
            Room.objects.filter(
                property_id=property_id,
                room_type_id=room_type_id,
                is_active=True,
            )
            .exclude(status__in=_UNAVAILABLE_ROOM_STATUSES)
            .count()
        )

        records = RoomAvailability.objects.filter(
            property_id=property_id,
            room_type_id=room_type_id,
            date__in=nights
        )
        record_map = {r.date: r for r in records}

        for d in nights:
            rec = record_map.get(d)
            if rec is not None:
                avail = rec.available_rooms + max(0, live_total - rec.total_rooms)
            else:
                avail = live_total
            if avail < requested_count:
                return False
        return True

    @classmethod
    def get_eligible_rooms_and_default(
        cls,
        property_id,
        check_in_date,
        check_out_date,
        adults=1,
        room_type_id=None,
        available_room_type_ids=None,
    ):
        """
        Return (eligible_rooms, default_room) for a property and date range without mutating DB state.
        `default_room` is strictly the last added room on the property (matching optional room_type_id)
        ONLY if that last added room is currently available and conflict-free; otherwise None.
        """
        from apps.operations.models import MaintenanceTicket
        from apps.reservations.models import ReservationRoom

        all_rooms_qs = (
            Room.objects.filter(property_id=property_id)
            .select_related('room_type', 'floor')
        )
        if room_type_id:
            all_rooms_qs = all_rooms_qs.filter(room_type_id=room_type_id)

        last_added_room = (
            all_rooms_qs
            .order_by(F('created_at').desc(nulls_last=True), '-room_number')
            .first()
        )

        candidate_rooms = list(
            all_rooms_qs.filter(
                is_active=True,
                status='AVAILABLE',
                room_type__is_active=True,
                room_type__max_occupancy__gte=adults,
            ).order_by('room_number')
        )
        if not candidate_rooms:
            return [], None

        candidate_ids = [r.id for r in candidate_rooms]
        blocked_maint_ids = set(
            MaintenanceTicket.objects.filter(
                room_id__in=candidate_ids,
                blocks_room=True,
                status__in=_BLOCKING_MAINTENANCE_STATUSES,
            ).values_list('room_id', flat=True)
        )
        conflicting_room_ids = set(
            ReservationRoom.objects.filter(
                allocated_room_id__in=candidate_ids,
                reservation__status__in=('PENDING', 'CONFIRMED', 'CHECKED_IN', 'IN_HOUSE'),
                reservation__check_in_date__lt=check_out_date,
                reservation__check_out_date__gt=check_in_date,
            ).values_list('allocated_room_id', flat=True)
        )

        if available_room_type_ids is None:
            rt_ids = {r.room_type_id for r in candidate_rooms}
            available_room_type_ids = {
                rt_id
                for rt_id in rt_ids
                if cls.check_availability(property_id, rt_id, check_in_date, check_out_date, requested_count=1)
            }

        eligible_rooms = [
            r
            for r in candidate_rooms
            if r.id not in blocked_maint_ids
            and r.id not in conflicting_room_ids
            and r.room_type_id in available_room_type_ids
        ]

        eligible_id_set = {r.id for r in eligible_rooms}
        default_room = last_added_room if (last_added_room and last_added_room.id in eligible_id_set) else None
        return eligible_rooms, default_room

    @classmethod
    def check_physical_room_conflict(cls, room, check_in_date, check_out_date, exclude_reservation_id=None) -> bool:
        """Return True iff `room` is already allocated to an overlapping active reservation."""
        from apps.reservations.models import ReservationRoom
        qs = ReservationRoom.objects.filter(
            allocated_room=room,
            reservation__status__in=['PENDING', 'CONFIRMED', 'CHECKED_IN', 'IN_HOUSE'],
            reservation__check_in_date__lt=check_out_date,
            reservation__check_out_date__gt=check_in_date,
        )
        if exclude_reservation_id:
            qs = qs.exclude(reservation_id=exclude_reservation_id)
        return qs.exists()

    @classmethod
    def lock_inventory(cls, property_id, room_type_id, check_in_date, check_out_date, requested_count=1):
        """
        Concurrency-safe atomic lock combining:
        1. `select_for_update()` for strict PostgreSQL row serialization.
        2. Atomic conditional `F()` update (`available_rooms >= requested_count`) so
           even non-row-locking backends (SQLite) cannot double-decrement under race conditions.
        Must be executed inside an active `transaction.atomic()` block.
        """
        if requested_count < 1:
            raise ValidationError("Requested room count must be at least 1.")
        nights = list(cls.get_date_range(check_in_date, check_out_date))
        if not nights:
            raise ValidationError("Invalid stay dates.")

        locked_records = list(
            RoomAvailability.objects.select_for_update().filter(
                property_id=property_id,
                room_type_id=room_type_id,
                date__in=nights
            )
        )

        if len(locked_records) != len(nights):
            raise ValidationError("Availability records incomplete for selected date range.")

        for rec in locked_records:
            if rec.available_rooms < requested_count:
                raise ValidationError(
                    f"Room type sold out on {rec.date}. Available: {rec.available_rooms}, Requested: {requested_count}"
                )

        updated_count = (
            RoomAvailability.objects.filter(
                property_id=property_id,
                room_type_id=room_type_id,
                date__in=nights,
                available_rooms__gte=requested_count,
            ).update(
                available_rooms=F('available_rooms') - requested_count,
                locked_rooms=F('locked_rooms') + requested_count,
            )
        )
        if updated_count != len(nights):
            raise ValidationError("Concurrent booking exhausted room inventory. Please retry.")

        return True

    @classmethod
    def release_inventory(cls, property_id, room_type_id, check_in_date, check_out_date, requested_count=1):
        """
        Atomically releases previously locked inventory back to the available pool,
        clamped safely between 0 and `total_rooms`.
        """
        if requested_count < 1:
            return
        nights = list(cls.get_date_range(check_in_date, check_out_date))
        if not nights:
            return
        with transaction.atomic():
            RoomAvailability.objects.select_for_update().filter(
                property_id=property_id,
                room_type_id=room_type_id,
                date__in=nights
            )
            RoomAvailability.objects.filter(
                property_id=property_id,
                room_type_id=room_type_id,
                date__in=nights,
            ).update(
                available_rooms=Least(F('total_rooms'), F('available_rooms') + requested_count),
                locked_rooms=Greatest(Value(0), F('locked_rooms') - requested_count),
            )
