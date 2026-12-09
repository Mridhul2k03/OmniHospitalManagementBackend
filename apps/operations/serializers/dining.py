"""Dining POS serializers."""
from ..models import DiningTable, MenuItem, DiningOrder, DiningOrderItem


def serialize_dining_table(table: DiningTable) -> dict:
    prefetched = getattr(table, '_active_orders', None)
    if prefetched is not None:
        active_order = prefetched[0] if prefetched else None
    else:
        active_order = table.orders.filter(
            status__in=['draft', 'sent', 'preparing', 'ready', 'served', 'billing']
        ).first()
    return {
        "id": str(table.id),
        "propertyId": str(table.property_id) if table.property_id else None,
        "tableNumber": table.table_number,
        "section": table.section.name if table.section else "Main Dining Hall",
        "capacity": table.capacity,
        "status": table.status,
        "currentServer": table.current_server.full_name if table.current_server else "Staff",
        "activeOrderId": str(active_order.id) if active_order else None,
    }


def serialize_menu_item(item: MenuItem) -> dict:
    return {
        "id": str(item.id),
        "propertyId": str(item.property_id) if item.property_id else None,
        "code": item.code,
        "name": item.name,
        "category": item.category.name if item.category else "Mains",
        "description": item.description,
        "price": float(item.price),
        "station": item.station,
        "isAvailable": item.is_available,
        "preparationTimeMinutes": item.preparation_time_minutes,
    }


def serialize_dining_order_item(item: DiningOrderItem) -> dict:
    return {
        "id": str(item.id),
        "menuItemId": str(item.menu_item_id),
        "name": item.menu_item.name if item.menu_item_id else "",
        "quantity": item.quantity,
        "unitPrice": float(item.unit_price),
        "totalPrice": float(item.total_price),
        "station": item.station,
        "status": item.status,
        "specialInstructions": item.special_instructions,
        "kotTicketId": str(item.kot_ticket_id) if item.kot_ticket_id else None,
    }


def serialize_dining_order(order: DiningOrder) -> dict:
    items = order.items.select_related('menu_item').all()
    kot_ids = [str(kid) for kid in order.kot_tickets.values_list('id', flat=True)]
    return {
        "id": str(order.id),
        "orderNumber": order.order_number,
        "propertyId": str(order.property_id) if order.property_id else None,
        "tableId": str(order.table_id) if order.table_id else None,
        "tableNumber": order.table.table_number if order.table_id else "",
        "status": order.status,
        "guestCount": order.guest_count,
        "guestName": order.guest_name,
        "guestRoom": order.guest_room,
        "serverName": order.server.full_name if order.server else "Staff",
        "subtotal": float(order.subtotal),
        "taxAmount": float(order.tax_amount),
        "serviceCharge": float(order.service_charge),
        "discountAmount": float(order.discount_amount),
        "totalAmount": float(order.total_amount),
        "folioId": str(order.folio_id) if order.folio_id else None,
        "billedChargeEventId": str(order.billed_charge_event_id) if order.billed_charge_event_id else None,
        "paymentMethod": order.payment_method,
        "billedAt": order.billed_at.isoformat() if order.billed_at else None,
        "kotTicketIds": kot_ids,
        "items": [serialize_dining_order_item(it) for it in items],
        "createdAt": order.created_at.isoformat() if order.created_at else None,
        "updatedAt": order.updated_at.isoformat() if order.updated_at else None,
    }
