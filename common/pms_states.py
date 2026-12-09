"""
Centralized PMS State Machines for Reservation, Room, and Stay lifecycles.
"""
from typing import Dict, FrozenSet
from django.core.exceptions import ValidationError as DjangoValidationError

RESERVATION_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    'PENDING': frozenset({'CONFIRMED', 'CHECKED_IN', 'IN_HOUSE', 'CANCELLED', 'NO_SHOW'}),
    'CONFIRMED': frozenset({'CHECKED_IN', 'IN_HOUSE', 'CANCELLED', 'NO_SHOW'}),
    'CHECKED_IN': frozenset({'IN_HOUSE', 'CHECKED_OUT'}),
    'IN_HOUSE': frozenset({'CHECKED_OUT'}),
    'CHECKED_OUT': frozenset(),
    'CANCELLED': frozenset(),
    'NO_SHOW': frozenset(),
}

ROOM_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    'AVAILABLE': frozenset({'RESERVED', 'OCCUPIED', 'DIRTY', 'CLEANING', 'INSPECTION', 'OUT_OF_ORDER', 'MAINTENANCE', 'BLOCKED'}),
    'RESERVED': frozenset({'AVAILABLE', 'OCCUPIED', 'DIRTY', 'OUT_OF_ORDER', 'MAINTENANCE', 'BLOCKED'}),
    'OCCUPIED': frozenset({'DIRTY'}),
    'DIRTY': frozenset({'CLEANING', 'INSPECTION', 'AVAILABLE', 'OUT_OF_ORDER', 'MAINTENANCE', 'BLOCKED'}),
    'CLEANING': frozenset({'INSPECTION', 'AVAILABLE', 'DIRTY', 'OUT_OF_ORDER', 'MAINTENANCE', 'BLOCKED'}),
    'INSPECTION': frozenset({'AVAILABLE', 'OCCUPIED', 'DIRTY', 'CLEANING', 'OUT_OF_ORDER', 'MAINTENANCE', 'BLOCKED'}),
    'OUT_OF_ORDER': frozenset({'AVAILABLE', 'DIRTY', 'MAINTENANCE'}),
    'MAINTENANCE': frozenset({'AVAILABLE', 'DIRTY', 'OUT_OF_ORDER'}),
    'BLOCKED': frozenset({'AVAILABLE', 'DIRTY', 'MAINTENANCE', 'OUT_OF_ORDER'}),
}


def validate_reservation_transition(current_status: str, target_status: str) -> None:
    """Validate that a Reservation state transition is permitted by the PMS lifecycle."""
    if current_status == target_status:
        return
    allowed = RESERVATION_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise DjangoValidationError(
            f"Invalid reservation status transition from '{current_status}' to '{target_status}'."
        )


def validate_room_transition(current_status: str, target_status: str) -> None:
    """Validate that a Room state transition obeys front-office & housekeeping rules."""
    if current_status == target_status:
        return
    allowed = ROOM_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise DjangoValidationError(
            f"Invalid room status transition from '{current_status}' to '{target_status}'."
        )


def validate_room_assignable(room, for_checkin: bool = False) -> None:
    """
    Validate that a physical Room can be assigned to a reservation, check-in, or room transfer.
    Rejects out-of-service, maintenance-blocked, and (for check-in) uncleaned rooms.
    """
    if not room.is_active or room.status in ('OUT_OF_ORDER', 'BLOCKED', 'MAINTENANCE'):
        raise DjangoValidationError(
            f"Room {room.room_number} is unavailable for assignment (status: {room.status})."
        )

    from apps.operations.models import MaintenanceTicket, HousekeepingTask
    has_blocking_maint = MaintenanceTicket.objects.filter(
        room=room,
        blocks_room=True,
        status__in=(
            'open', 'triaged', 'assigned', 'in_progress',
            'on_hold', 'waiting_parts', 'waiting_vendor',
        ),
    ).exists()
    if has_blocking_maint:
        raise DjangoValidationError(
            f"Room {room.room_number} is blocked by an active maintenance work order."
        )

    if for_checkin:
        if room.status not in ('AVAILABLE', 'INSPECTION', 'RESERVED'):
            raise DjangoValidationError(
                f"Room {room.room_number} is not ready for check-in. Current status: {room.status}"
            )
        has_failed_or_dirty_hk = HousekeepingTask.objects.filter(
            room=room,
            status__in=('dirty', 'inspected_failed'),
        ).exists()
        if has_failed_or_dirty_hk and room.status != 'AVAILABLE':
            raise DjangoValidationError(
                f"Room {room.room_number} has pending dirty/failed housekeeping inspection."
            )
