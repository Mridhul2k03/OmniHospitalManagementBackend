"""Maintenance and engineering work order serializers."""
from ..models import MaintenanceTicket


def serialize_maintenance_ticket(ticket: MaintenanceTicket) -> dict:
    return {
        "id": str(ticket.id),
        "ticketNumber": ticket.ticket_number,
        "propertyId": str(ticket.property_id),
        "roomId": str(ticket.room_id) if ticket.room_id else None,
        "roomNumber": ticket.room.room_number if ticket.room else "",
        "roomStatus": ticket.room.status if ticket.room else "",
        "area": ticket.area,
        "title": ticket.title,
        "description": ticket.description,
        "priority": ticket.priority,
        "status": ticket.status,
        "blocksRoom": ticket.blocks_room,
        "estimatedCost": float(ticket.estimated_cost) if ticket.estimated_cost is not None else 0,
        "category": ticket.category.code if ticket.category else "general",
        "assignedTechnician": ticket.assigned_to.full_name if ticket.assigned_to else "Unassigned",
        "technicianId": str(ticket.assigned_to_id) if ticket.assigned_to_id else None,
        "resolutionNotes": ticket.resolution_notes,
        "startedAt": ticket.started_at.isoformat() if ticket.started_at else None,
        "completedAt": ticket.completed_at.isoformat() if ticket.completed_at else None,
        "createdAt": ticket.created_at.isoformat() if ticket.created_at else None,
    }
