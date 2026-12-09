"""Housekeeping and Lost & Found serializers."""
from ..models import HousekeepingTask, LostAndFoundItem


def serialize_housekeeping_task(task: HousekeepingTask) -> dict:
    attendant = task.assigned_to.full_name if task.assigned_to else "Unassigned"
    return {
        "id": str(task.id),
        "propertyId": str(task.property_id) if task.property_id else (str(task.room.property_id) if task.room_id and task.room else None),
        "roomId": str(task.room_id),
        "roomNumber": task.room.room_number if task.room else "",
        "roomStatus": task.room.status if task.room else "",
        "floorNumber": task.room.floor.floor_number if task.room and task.room.floor else 1,
        "roomTypeName": task.room.room_type.name if task.room and task.room.room_type else "",
        "taskType": task.task_type.code if task.task_type else "turnover",
        "status": task.status,
        "priority": task.priority,
        "assignedToId": str(task.assigned_to_id) if task.assigned_to_id else None,
        "assignedAttendantName": attendant,
        "assignedTo": attendant,
        "inspectedBy": task.inspected_by.full_name if task.inspected_by else None,
        "inspectedAt": task.inspected_at.isoformat() if task.inspected_at else None,
        "startedAt": task.started_at.isoformat() if task.started_at else None,
        "completedAt": task.completed_at.isoformat() if task.completed_at else None,
        "roomStatusBefore": task.room_status_before,
        "roomStatusAfter": task.room_status_after,
        "checklist": task.checklist or [],
        "notes": task.inspection_notes,
    }


def serialize_lost_found(item: LostAndFoundItem) -> dict:
    finder = item.found_by.full_name if item.found_by else (item.guest_name or "Staff")
    return {
        "id": str(item.id),
        "propertyId": str(item.property_id) if item.property_id else None,
        "itemId": item.item_id,
        "roomId": str(item.room_id) if item.room_id else None,
        "roomNumber": item.room.room_number if item.room_id and item.room else "",
        "itemDescription": item.description,
        "category": item.category,
        "locationFound": item.location_found,
        "foundLocation": item.location_found,
        "storageLocation": item.storage_location,
        "status": item.status,
        "finderName": finder,
        "foundBy": finder,
        "dateFound": item.found_at.strftime("%Y-%m-%d") if item.found_at else "",
        "foundDate": item.found_at.strftime("%Y-%m-%d") if item.found_at else "",
        "claimantName": item.claimed_guest_name,
        "verifiedBy": item.verified_by.full_name if item.verified_by else None,
        "claimedAt": item.claimed_at.isoformat() if item.claimed_at else None,
        "notes": item.notes,
    }
