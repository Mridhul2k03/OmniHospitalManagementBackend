"""Kitchen Display System (KDS) and KOT serializers."""
from ..models import KitchenStation, KOTTicket, KOTItem


def serialize_kitchen_station(station: KitchenStation) -> dict:
    return {
        "id": str(station.id),
        "propertyId": str(station.property_id) if station.property_id else None,
        "name": station.name,
        "code": station.code,
        "description": station.description,
        "displayOrder": station.display_order,
        "isActive": station.is_active,
    }


def serialize_kot_item(it: KOTItem) -> dict:
    return {
        "id": str(it.id),
        "itemId": str(it.id),
        "orderItemId": str(it.order_item_id),
        "menuItemId": str(it.order_item.menu_item_id),
        "name": it.order_item.menu_item.name,
        "quantity": it.quantity,
        "specialInstructions": it.special_instructions,
        "station": it.order_item.station,
        "status": it.status,
        "startedAt": it.started_at.isoformat() if it.started_at else None,
        "completedAt": it.completed_at.isoformat() if it.completed_at else None,
    }


def serialize_kot_ticket(ticket: KOTTicket) -> dict:
    items = ticket.items.select_related('order_item__menu_item').all()
    return {
        "id": str(ticket.id),
        "propertyId": str(ticket.property_id) if ticket.property_id else None,
        "ticketNumber": ticket.ticket_number,
        "orderId": str(ticket.order_id),
        "orderNumber": ticket.order.order_number if ticket.order_id and ticket.order else "",
        "tableNumber": ticket.table_number,
        "roomNumber": ticket.order.guest_room if ticket.order else "",
        "station": ticket.station.code if ticket.station else "grill",
        "status": ticket.status,
        "priority": ticket.priority,
        "serverName": ticket.server_name,
        "guestCount": ticket.guest_count,
        "specialInstructions": ticket.special_instructions,
        "acknowledgedAt": ticket.acknowledged_at.isoformat() if ticket.acknowledged_at else None,
        "completedAt": ticket.completed_at.isoformat() if ticket.completed_at else None,
        "items": [serialize_kot_item(it) for it in items],
        "createdAt": ticket.created_at.isoformat() if ticket.created_at else None,
    }
