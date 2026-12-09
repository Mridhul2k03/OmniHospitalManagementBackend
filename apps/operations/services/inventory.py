"""Inventory stock movement ledger and Procurement PO workflow services."""
import uuid
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from common.finance import assert_positive_money
from common.tenancy.access import filter_queryset_by_property_scope
from ..models import (
    PurchaseOrder,
    PurchaseOrderItem,
    StockCategory,
    StockItem,
    StockMovement,
)
from ..serializers import serialize_purchase_order, serialize_stock_item
from .base import parse_decimal, require_authorized_property
from .events import OperationalEventService


PO_STATUS_TRANSITIONS = {
    'draft': {'dispatched', 'cancelled'},
    'dispatched': {'delivered', 'received', 'cancelled'},
    'delivered': {'received', 'cancelled'},
    'received': set(),
    'cancelled': set(),
}


_parse_dec = parse_decimal


class InventoryService:
    """Auditable atomic StockItem & StockMovement ledger service."""

    @classmethod
    @transaction.atomic
    def create_item(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        cat_name = data.get("category", "General")
        cat_code = cat_name.lower().replace(" ", "-")[:32]
        cat, _ = StockCategory.objects.get_or_create(
            organization=organization,
            code=cat_code,
            defaults={"name": cat_name, "property": prop},
        )
        current_stock = _parse_dec(data.get("currentStock", 0), field_name="currentStock")
        reorder_point = _parse_dec(data.get("reorderPoint", 10), field_name="reorderPoint")
        unit_cost = _parse_dec(data.get("unitCost", 0), field_name="unitCost")
        if current_stock < Decimal("0.00"):
            raise ValidationError("currentStock cannot be negative.")
        if reorder_point < Decimal("0.00"):
            raise ValidationError("reorderPoint cannot be negative.")
        if unit_cost < Decimal("0.00"):
            raise ValidationError("unitCost cannot be negative.")

        sku = (data.get("sku") or f"SKU-{uuid.uuid4().hex[:6].upper()}").strip()
        if StockItem.objects.filter(organization=organization, sku=sku).exists():
            raise ValidationError(f"Stock item with SKU '{sku}' already exists.")

        item = StockItem.objects.create(
            organization=organization,
            property=prop,
            sku=sku,
            name=data.get("name", "Stock Item"),
            category=cat,
            unit=data.get("unit", "Units"),
            current_stock=current_stock,
            reorder_point=reorder_point,
            unit_cost=unit_cost,
            store_location=data.get("storeLocation", ""),
        )
        item.sync_status()
        item.save(update_fields=['status'])

        if current_stock > Decimal("0.00"):
            StockMovement.objects.create(
                organization=organization,
                property=prop,
                stock_item=item,
                movement_type='IN',
                quantity=current_stock,
                balance_after=item.current_stock,
                reason='Opening stock',
                performed_by=user if user and getattr(user, 'is_authenticated', False) else None,
            )
        return item

    @classmethod
    @transaction.atomic
    def adjust_stock(
        cls,
        organization,
        item_id,
        new_stock=None,
        delta=None,
        reason='Manual adjustment',
        user=None,
        idempotency_key='',
        reference='',
    ):
        qs = StockItem.objects.for_user(user) if user is not None else StockItem.objects
        item = qs.select_for_update().select_related('property').filter(organization=organization, id=item_id).first()
        if not item:
            return None

        clean_key = (idempotency_key or '').strip()
        if clean_key:
            existing_mv = StockMovement.objects.filter(
                organization=organization,
                idempotency_key=clean_key,
            ).first()
            if existing_mv:
                return item

        if new_stock is not None:
            target = _parse_dec(new_stock, field_name='currentStock')
            if target < Decimal('0.00'):
                raise ValidationError("Stock cannot be negative.")
            change = target - item.current_stock
            item.current_stock = target
            item.sync_status()
            item.save(update_fields=['current_stock', 'status', 'updated_at'])
            m_type = 'ADJUSTMENT'
        elif delta is not None:
            change = _parse_dec(delta, field_name='delta')
            if change < Decimal('0.00'):
                # Atomic conditional decrement rejects concurrent overspending
                needed = abs(change)
                updated_rows = StockItem.objects.filter(
                    pk=item.pk,
                    current_stock__gte=needed,
                ).update(current_stock=F('current_stock') + change)
                if updated_rows == 0:
                    raise ValidationError("Insufficient stock.")
                item.refresh_from_db()
                m_type = 'OUT'
            else:
                StockItem.objects.filter(pk=item.pk).update(current_stock=F('current_stock') + change)
                item.refresh_from_db()
                m_type = 'IN'
            item.sync_status()
            item.save(update_fields=['status', 'updated_at'])
        else:
            return item

        StockMovement.objects.create(
            organization=organization,
            property=item.property,
            stock_item=item,
            movement_type=m_type,
            quantity=abs(change),
            balance_after=item.current_stock,
            reason=reason or 'Manual adjustment',
            reference=reference or '',
            idempotency_key=clean_key,
            performed_by=user if user and getattr(user, 'is_authenticated', False) else None,
        )

        event_type = (
            'INVENTORY_LOW_STOCK'
            if item.status in ('low_stock', 'reorder_required', 'out_of_stock')
            else 'INVENTORY_STOCK_ADJUSTED'
        )
        OperationalEventService.emit(
            organization=organization,
            channel='inventory',
            event_type=event_type,
            entity_type='StockItem',
            entity_id=item.id,
            payload=serialize_stock_item(item),
            property_obj=item.property,
        )
        return item

    @classmethod
    def consume_stock(
        cls,
        organization,
        item_id,
        quantity,
        department='dining',
        reference='',
        reason='',
        user=None,
        idempotency_key='',
    ):
        """Controlled stock consumption entrypoint for operational departments (Dining, Housekeeping, Maintenance)."""
        qty = assert_positive_money(_parse_dec(quantity, field_name='quantity'), field_name='quantity')
        dept_label = str(department or 'operations').upper()
        item = cls.adjust_stock(
            organization=organization,
            item_id=item_id,
            delta=-qty,
            reason=f"[{dept_label}] {reason or 'Department consumption'}".strip(),
            reference=reference or dept_label,
            user=user,
            idempotency_key=idempotency_key,
        )
        return item


class ProcurementService:
    """Authoritative Purchase Order lifecycle & Goods Receipt workflow service."""

    VALID_PO_STATUSES = {c[0] for c in PurchaseOrder.STATUS_CHOICES}

    @classmethod
    @transaction.atomic
    def create_purchase_order(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for purchase order.")

        initial_status = str(data.get("status", "dispatched")).lower()
        if initial_status not in ('draft', 'dispatched'):
            raise ValidationError("New purchase orders must start in 'draft' or 'dispatched' status.")

        po = PurchaseOrder.objects.create(
            organization=organization,
            property=prop,
            po_number=f"PO-{uuid.uuid4().hex[:6].upper()}",
            supplier_name=data.get("supplierName", "Approved Vendor"),
            supplier_contact=data.get("supplierContact", ""),
            status=initial_status,
            ordered_by=user if user and getattr(user, 'is_authenticated', False) else None,
            notes=data.get("notes", ""),
        )

        # Normalize either `items` array or legacy single `itemId` + `quantity`
        raw_items = data.get("items")
        if not raw_items and data.get("itemId"):
            raw_items = [{"itemId": data["itemId"], "quantity": data.get("quantity", 10), "unitCost": data.get("unitCost")}]

        total_amount = Decimal("0.00")
        if raw_items:
            scoped_items = filter_queryset_by_property_scope(
                StockItem.objects.select_related('property'),
                user,
                property_field='property',
            ).filter(organization=organization)

            for line in raw_items:
                item_id = line.get("itemId")
                if not item_id:
                    raise ValidationError("Each purchase order item requires itemId.")
                try:
                    parsed_id = uuid.UUID(str(item_id))
                except (ValueError, TypeError):
                    raise ValidationError("Invalid StockItem UUID in purchase order.")

                stock_item = StockItem.objects.filter(organization=organization, id=parsed_id).first()
                if not stock_item:
                    raise ValidationError("Stock item not found in organization.")
                if stock_item.property_id and stock_item.property_id != prop.id:
                    raise PermissionDenied("Stock item belongs to a different property than this purchase order.")
                if not scoped_items.filter(id=stock_item.id).exists():
                    raise PermissionDenied("You do not have access to this stock item.")

                qty = assert_positive_money(_parse_dec(line.get("quantity", 1), field_name="quantity"), field_name="quantity")
                cost = (
                    _parse_dec(line["unitCost"], field_name="unitCost")
                    if line.get("unitCost") is not None
                    else stock_item.unit_cost
                )
                if cost < Decimal("0.00"):
                    raise ValidationError("unitCost cannot be negative.")

                PurchaseOrderItem.objects.create(
                    organization=organization,
                    purchase_order=po,
                    stock_item=stock_item,
                    quantity=qty,
                    unit_cost=cost,
                )
                total_amount += (qty * cost).quantize(Decimal("0.01"))

            po.total_amount = total_amount
            po.save(update_fields=['total_amount', 'updated_at'])

        OperationalEventService.emit(
            organization=organization,
            channel='inventory',
            event_type='PURCHASE_ORDER_CREATED',
            entity_type='PurchaseOrder',
            entity_id=po.id,
            payload=serialize_purchase_order(po),
            property_obj=prop,
        )
        return po

    @classmethod
    @transaction.atomic
    def transition_po_status(cls, po, new_status, actor=None, notes=None):
        locked = PurchaseOrder.objects.select_for_update().select_related('property').get(pk=po.pk)
        target = str(new_status or '').lower()
        if target not in cls.VALID_PO_STATUSES:
            raise ValidationError(f"Unsupported purchase order status '{new_status}'.")
        if target == 'received':
            return cls.receive_purchase_order(locked, actor=actor, notes=notes)

        if target != locked.status:
            allowed = PO_STATUS_TRANSITIONS.get(locked.status, set())
            if target not in allowed:
                raise ValidationError(
                    f"Invalid purchase order transition from '{locked.status}' to '{target}'."
                )
            locked.status = target
        if notes is not None:
            locked.notes = notes
        locked.save(update_fields=['status', 'notes', 'updated_at'])
        return locked

    @classmethod
    @transaction.atomic
    def receive_purchase_order(cls, po, actor=None, notes=None):
        locked = PurchaseOrder.objects.select_for_update().select_related('property').get(pk=po.pk)
        if locked.status in ('received', 'cancelled'):
            raise ValidationError(f"Cannot receive purchase order with status '{locked.status}'.")
        if locked.status == 'draft':
            raise ValidationError("Draft purchase orders must be dispatched before goods receipt.")

        line_items = list(locked.items.select_related('stock_item').order_by('stock_item_id'))
        if not line_items:
            raise ValidationError("Purchase order has no items to receive.")

        for line in line_items:
            InventoryService.adjust_stock(
                organization=locked.organization,
                item_id=line.stock_item_id,
                delta=line.quantity,
                reason=f"Goods Receipt for {locked.po_number}",
                reference=locked.po_number,
                user=actor,
                idempotency_key=f"po-receive-{locked.id}-{line.id}",
            )

        locked.status = 'received'
        locked.received_at = timezone.now()
        locked.received_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
        if notes is not None:
            locked.notes = notes
        locked.save(update_fields=['status', 'received_at', 'received_by', 'notes', 'updated_at'])

        emit_audit_event(
            action='PURCHASE_ORDER_RECEIVED',
            resource_type='PurchaseOrder',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={'po_number': locked.po_number, 'total_amount': str(locked.total_amount)},
        )
        OperationalEventService.emit(
            organization=locked.organization,
            channel='inventory',
            event_type='PURCHASE_ORDER_RECEIVED',
            entity_type='PurchaseOrder',
            entity_id=locked.id,
            payload=serialize_purchase_order(locked),
            property_obj=locked.property,
        )
        return locked
