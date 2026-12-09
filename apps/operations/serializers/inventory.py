"""Inventory & Procurement serializers."""
from ..models import PurchaseOrder, PurchaseOrderItem, StockItem, StockMovement


def serialize_stock_item(item: StockItem) -> dict:
    return {
        "id": str(item.id),
        "propertyId": str(item.property_id) if item.property_id else None,
        "sku": item.sku,
        "name": item.name,
        "category": item.category.name if item.category else "General",
        "currentStock": float(item.current_stock),
        "reorderPoint": float(item.reorder_point),
        "unit": item.unit,
        "unitCost": float(item.unit_cost),
        "storeLocation": item.store_location,
        "status": item.status,
    }


def serialize_stock_movement(movement: StockMovement) -> dict:
    return {
        "id": str(movement.id),
        "propertyId": str(movement.property_id) if movement.property_id else None,
        "stockItemId": str(movement.stock_item_id),
        "stockItemName": movement.stock_item.name if movement.stock_item_id else "",
        "sku": movement.stock_item.sku if movement.stock_item_id else "",
        "movementType": movement.movement_type,
        "quantity": float(movement.quantity),
        "balanceAfter": float(movement.balance_after),
        "reason": movement.reason,
        "reference": movement.reference,
        "performedBy": movement.performed_by.full_name if movement.performed_by else None,
        "createdAt": movement.created_at.isoformat() if movement.created_at else None,
    }


def serialize_purchase_order_item(item: PurchaseOrderItem) -> dict:
    return {
        "id": str(item.id),
        "itemId": str(item.stock_item_id),
        "itemName": item.stock_item.name if item.stock_item_id else "",
        "sku": item.stock_item.sku if item.stock_item_id else "",
        "quantity": float(item.quantity),
        "unitCost": float(item.unit_cost),
        "lineTotal": float(item.quantity * item.unit_cost),
    }


def serialize_purchase_order(po: PurchaseOrder) -> dict:
    items = list(po.items.select_related('stock_item').all())
    first_item = items[0] if items else None
    return {
        "id": str(po.id),
        "propertyId": str(po.property_id) if po.property_id else None,
        "poNumber": po.po_number,
        "itemId": str(first_item.stock_item_id) if first_item else None,
        "itemName": first_item.stock_item.name if first_item else po.supplier_name,
        "quantity": float(first_item.quantity) if first_item else 0,
        "supplierName": po.supplier_name,
        "supplierContact": po.supplier_contact,
        "totalAmount": float(po.total_amount),
        "status": po.status,
        "receivedAt": po.received_at.isoformat() if po.received_at else None,
        "receivedBy": po.received_by.full_name if po.received_by else None,
        "items": [serialize_purchase_order_item(it) for it in items],
        "createdAt": po.created_at.isoformat() if po.created_at else None,
    }
