"""Restaurant POS domain services: tables, menu, dining orders, restaurant billing, and folio posting."""
import uuid
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from common.finance import assert_positive_money, quantize_money
from apps.billing.models import ChargeEvent
from apps.billing.services import DepartmentBillingService
from ..models import (
    DiningSection,
    DiningTable,
    MenuCategory,
    MenuItem,
    DiningOrder,
    DiningOrderItem,
    KOTTicket,
)
from ..serializers import (
    serialize_dining_table,
    serialize_menu_item,
    serialize_dining_order,
)
from .base import parse_decimal, require_authorized_property
from .events import OperationalEventService
from .kitchen import KitchenService, KOTService  # noqa: F401 (backward-compatible re-export)


ORDER_STATUS_TRANSITIONS = {
    'draft': {'sent', 'billing', 'paid', 'cancelled', 'void'},
    'sent': {'preparing', 'ready', 'served', 'billing', 'cancelled', 'void'},
    'preparing': {'ready', 'served', 'billing', 'cancelled', 'void'},
    'ready': {'served', 'billing', 'cancelled', 'void'},
    'served': {'billing', 'paid', 'cancelled', 'void'},
    'billing': {'paid', 'served', 'cancelled', 'void'},
    'paid': set(),
    'cancelled': set(),
    'void': set(),
}

ACTIVE_ORDER_STATUSES = ('draft', 'sent', 'preparing', 'ready', 'served', 'billing')
TERMINAL_ORDER_STATUSES = ('paid', 'cancelled', 'void')


def _parse_decimal(value, default='0.00', field_name='amount'):
    return parse_decimal(value, default=default, field_name=field_name, quantize_to=None)


class DiningTableService:
    """Service managing dining sections and table lifecycle."""

    VALID_STATUSES = {c[0] for c in DiningTable.STATUS_CHOICES}

    @classmethod
    @transaction.atomic
    def create_table(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        section_name = data.get("section", "Main Dining Hall")
        section_code = section_name.lower().replace(" ", "-")[:32]
        section, _ = DiningSection.objects.get_or_create(
            organization=organization,
            code=section_code,
            defaults={"name": section_name, "property": prop},
        )
        table_num = data.get("tableNumber") or f"T-{DiningTable.objects.filter(organization=organization).count() + 1:02d}"
        if DiningTable.objects.filter(organization=organization, table_number=table_num).exists():
            raise ValidationError(f"Table {table_num} already exists.")
        table_status = data.get("status", "available")
        if table_status not in cls.VALID_STATUSES:
            raise ValidationError(f"Invalid table status '{table_status}'.")
        capacity = int(data.get("capacity", 4))
        if capacity < 1:
            raise ValidationError("Table capacity must be at least 1.")

        table = DiningTable.objects.create(
            organization=organization,
            property=prop,
            table_number=table_num,
            section=section,
            capacity=capacity,
            status=table_status,
        )
        return table, serialize_dining_table(table)

    @classmethod
    @transaction.atomic
    def update_table(cls, table, data):
        locked = DiningTable.objects.select_for_update().get(pk=table.pk)
        if "status" in data:
            if data["status"] not in cls.VALID_STATUSES:
                raise ValidationError(f"Invalid table status '{data['status']}'.")
            locked.status = data["status"]
        if "tableNumber" in data:
            locked.table_number = data["tableNumber"]
        if "capacity" in data:
            cap = int(data["capacity"])
            if cap < 1:
                raise ValidationError("Table capacity must be at least 1.")
            locked.capacity = cap
        if "section" in data:
            sec_name = data["section"]
            sec, _ = DiningSection.objects.get_or_create(
                organization=locked.organization,
                code=sec_name.lower().replace(" ", "-")[:32],
                defaults={"name": sec_name, "property": locked.property},
            )
            locked.section = sec
        locked.save()
        return locked, serialize_dining_table(locked)

    @classmethod
    @transaction.atomic
    def delete_table(cls, table):
        locked = DiningTable.objects.select_for_update().get(pk=table.pk)
        if locked.orders.filter(status__in=ACTIVE_ORDER_STATUSES).exists():
            raise ValidationError("Cannot remove a dining table while it has active dining orders.")
        locked.delete()


class MenuService:
    """Service managing menu categories and items."""

    VALID_STATIONS = {c[0] for c in MenuItem.STATION_CHOICES}

    @classmethod
    @transaction.atomic
    def create_menu_item(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        cat_name = data.get("category", "Mains")
        cat_code = cat_name.lower().replace(" ", "-")[:32]
        category, _ = MenuCategory.objects.get_or_create(
            organization=organization,
            code=cat_code,
            defaults={"name": cat_name, "property": prop},
        )
        name = data.get("name", "New Dish")
        price = assert_positive_money(_parse_decimal(data.get("price", "25.00"), field_name="price"), field_name="price")
        station = data.get("station", "grill")
        if station not in cls.VALID_STATIONS:
            raise ValidationError(f"Unsupported kitchen station '{station}'.")
        code = f"{name.lower().replace(' ', '-')[:48]}-{uuid.uuid4().hex[:6]}"
        item = MenuItem.objects.create(
            organization=organization,
            property=prop,
            name=name,
            code=code,
            category=category,
            description=data.get("description", ""),
            price=price,
            station=station,
            is_available=bool(data.get("isAvailable", True)),
        )
        return item, serialize_menu_item(item)

    @classmethod
    @transaction.atomic
    def update_menu_item(cls, item, data):
        locked = MenuItem.objects.select_for_update().get(pk=item.pk)
        if "name" in data:
            locked.name = data["name"]
        if "description" in data:
            locked.description = data["description"]
        if "category" in data:
            cat_name = data["category"]
            cat, _ = MenuCategory.objects.get_or_create(
                organization=locked.organization,
                code=cat_name.lower().replace(" ", "-")[:32],
                defaults={"name": cat_name, "property": locked.property},
            )
            locked.category = cat
        if "price" in data:
            locked.price = assert_positive_money(_parse_decimal(data["price"], field_name="price"), field_name="price")
        if "station" in data:
            if data["station"] not in cls.VALID_STATIONS:
                raise ValidationError(f"Unsupported kitchen station '{data['station']}'.")
            locked.station = data["station"]
        if "isAvailable" in data:
            locked.is_available = bool(data["isAvailable"])
        locked.save()
        return locked, serialize_menu_item(locked)


class DiningOrderService:
    """Service managing dining orders, status transitions, restaurant billing, and room folio posting."""

    @classmethod
    def _release_table_if_idle(cls, table):
        if table and not table.orders.filter(status__in=ACTIVE_ORDER_STATUSES).exists():
            if table.status in ('occupied', 'billing'):
                table.status = 'available'
                table.save(update_fields=['status', 'updated_at'])

    @classmethod
    @transaction.atomic
    def create_order(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        items_data = data.get("items") or []
        if not items_data:
            raise ValidationError("At least one item is required to create a dining order.")

        table_id = data.get("tableId")
        table_number = data.get("tableNumber") or "T-01"
        table = None
        if table_id:
            try:
                uuid.UUID(str(table_id))
                table = DiningTable.objects.for_user(user).filter(organization=organization, id=table_id).first()
            except (ValueError, TypeError):
                table = None
        if table is None:
            section, _ = DiningSection.objects.get_or_create(
                organization=organization,
                code='main-dining',
                defaults={'name': 'Main Dining Hall', 'property': prop},
            )
            table, table_created = DiningTable.objects.get_or_create(
                organization=organization,
                table_number=table_number,
                defaults={'section': section, 'status': 'occupied', 'property': prop},
            )
            if not table_created and prop and table.property_id and table.property_id != prop.id:
                raise PermissionDenied("Selected table belongs to another property.")

        effective_prop = prop or table.property
        if table.status == 'available':
            table.status = 'occupied'
            table.save(update_fields=['status', 'updated_at'])

        send_to_kitchen = bool(data.get("sendToKitchen", True))
        order = DiningOrder.objects.create(
            organization=organization,
            property=effective_prop,
            order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
            table=table,
            guest_count=int(data.get("guestCount") or 2),
            server=user if user and getattr(user, 'is_authenticated', False) else None,
            status='sent' if send_to_kitchen else 'draft',
            tax_amount=quantize_money(_parse_decimal(data.get("taxAmount", "0.00"), field_name="taxAmount")),
            service_charge=quantize_money(_parse_decimal(data.get("serviceCharge", "0.00"), field_name="serviceCharge")),
            discount_amount=quantize_money(_parse_decimal(data.get("discountAmount", "0.00"), field_name="discountAmount")),
            special_instructions=data.get("specialInstructions", ""),
            guest_name=data.get("guestName", ""),
            guest_room=data.get("roomNumber", "") or data.get("guestRoom", ""),
            sent_to_kitchen_at=timezone.now() if send_to_kitchen else None,
        )

        default_cat, _ = MenuCategory.objects.get_or_create(
            organization=organization,
            code='mains',
            defaults={'name': 'Mains', 'property': effective_prop},
        )

        created_items = []
        for idx, it in enumerate(items_data):
            menu_item = None
            raw_menu_id = it.get("menuItemId")
            if raw_menu_id:
                try:
                    menu_item = MenuItem.objects.for_user(user).filter(organization=organization, id=raw_menu_id).first()
                except (ValueError, TypeError):
                    menu_item = None
                if menu_item is None:
                    raise PermissionDenied("Menu item does not exist or is outside your property scope.")
                if not menu_item.is_available:
                    raise ValidationError(f"Menu item '{menu_item.name}' is currently unavailable.")
            else:
                item_name = it.get("name") or f"Menu Dish #{idx + 1}"
                menu_item = MenuItem.objects.filter(organization=organization, name=item_name).first()
                if not menu_item:
                    slug = f"{item_name[:40].lower().replace(' ', '-')}-{uuid.uuid4().hex[:4]}"
                    menu_item = MenuItem.objects.create(
                        organization=organization,
                        property=effective_prop,
                        name=item_name,
                        code=slug,
                        category=default_cat,
                        price=assert_positive_money(_parse_decimal(it.get("price", "25.00"), field_name="price"), field_name="price"),
                        station=(it.get("station") or "grill")[:20],
                    )

            qty = int(it.get("quantity") or 1)
            if qty < 1:
                raise ValidationError("Order item quantity must be at least 1.")

            oi = DiningOrderItem.objects.create(
                organization=organization,
                order=order,
                menu_item=menu_item,
                quantity=qty,
                unit_price=menu_item.price,
                special_instructions=it.get("specialInstructions", ""),
                status='sent' if send_to_kitchen else 'pending',
                station=(it.get("station") or menu_item.station)[:20],
            )
            created_items.append(oi)

        order.calculate_totals()
        if send_to_kitchen:
            KitchenService.create_tickets_for_order(
                order,
                items_qs=created_items,
                priority=(data.get("priority") or "normal").lower(),
                server_name=user.full_name if user and hasattr(user, 'full_name') else "Staff",
                special_instructions=order.special_instructions,
            )

        serialized = serialize_dining_order(order)
        OperationalEventService.emit(
            organization=organization,
            channel='dining',
            event_type='DINING_ORDER_CREATED',
            entity_type='DiningOrder',
            entity_id=order.id,
            payload=serialized,
            property_obj=effective_prop,
        )
        return order, serialized

    @classmethod
    @transaction.atomic
    def transition_status(cls, order, new_status, actor=None, reason=''):
        locked = DiningOrder.objects.select_for_update().select_related('table', 'property').get(pk=order.pk)
        target = str(new_status or '').lower()
        valid_choices = {c[0] for c in DiningOrder.STATUS_CHOICES}
        if target not in valid_choices:
            raise ValidationError(f"Unsupported dining order status '{new_status}'.")
        if target == locked.status:
            return locked, serialize_dining_order(locked)

        allowed = ORDER_STATUS_TRANSITIONS.get(locked.status, set())
        if target not in allowed:
            raise ValidationError(
                f"Cannot transition dining order from '{locked.status}' to '{target}'."
            )

        now = timezone.now()
        locked.status = target
        if target == 'sent' and not locked.sent_to_kitchen_at:
            locked.sent_to_kitchen_at = now
        elif target == 'served' and not locked.served_at:
            locked.served_at = now
        elif target == 'billing' and locked.table_id:
            locked.table.status = 'billing'
            locked.table.save(update_fields=['status', 'updated_at'])
        elif target in TERMINAL_ORDER_STATUSES:
            locked.closed_at = locked.closed_at or now
            if reason and target in ('cancelled', 'void'):
                locked.special_instructions = f"{locked.special_instructions}\n[{target.upper()}: {reason}]".strip()

        locked.save()

        if target in ('cancelled', 'void'):
            for oi in locked.items.exclude(status__in=['served', 'cancelled', 'void']):
                oi.status = target
                oi.save(update_fields=['status', 'updated_at'])
            for kt in locked.kot_tickets.exclude(status__in=['completed', 'cancelled']):
                KitchenService.cancel_ticket(kt, reason=reason or f"Order {target}", actor=actor)
            locked.calculate_totals()

        if target in TERMINAL_ORDER_STATUSES and locked.table_id:
            cls._release_table_if_idle(locked.table)

        serialized = serialize_dining_order(locked)
        OperationalEventService.emit(
            organization=locked.organization,
            channel='dining',
            event_type='DINING_ORDER_STATUS_CHANGED',
            entity_type='DiningOrder',
            entity_id=locked.id,
            payload=serialized,
            property_obj=locked.property,
        )
        return locked, serialized

    @classmethod
    def sync_order_status_from_kots(cls, order):
        """Synchronize DiningOrder lifecycle state when its KOT tickets progress in the kitchen."""
        if not order:
            return
        locked = DiningOrder.objects.select_for_update().get(pk=order.pk)
        if locked.status in ('served', 'billing', 'paid', 'cancelled', 'void'):
            return

        statuses = list(locked.kot_tickets.values_list('status', flat=True))
        if not statuses:
            return
        active = [s for s in statuses if s != 'cancelled']
        new_status = None
        if not active:
            new_status = 'cancelled'
        elif all(s in ('ready', 'completed') for s in active):
            new_status = 'ready'
        elif any(s in ('preparing', 'acknowledged') for s in active) and locked.status in ('draft', 'sent'):
            new_status = 'preparing'

        if new_status and new_status != locked.status:
            locked.status = new_status
            if new_status == 'cancelled':
                locked.closed_at = locked.closed_at or timezone.now()
            locked.save(update_fields=['status', 'closed_at', 'updated_at'])
            if new_status == 'cancelled' and locked.table_id:
                cls._release_table_if_idle(locked.table)

    @classmethod
    @transaction.atomic
    def bill_order_direct(cls, order, payment_method='CASH', tax_amount=None, service_charge=None, discount_amount=None, actor=None):
        """Settle a DiningOrder directly at the restaurant POS (non-folio tender)."""
        locked = DiningOrder.objects.select_for_update().select_related('table', 'property').get(pk=order.pk)
        if locked.status in TERMINAL_ORDER_STATUSES or locked.billed_at is not None or locked.billed_charge_event_id is not None:
            raise ValidationError("This dining order has already been billed or closed.")

        if tax_amount is not None:
            dec_tax = _parse_decimal(tax_amount, field_name='taxAmount')
            if dec_tax < Decimal('0.00'):
                raise ValidationError("taxAmount cannot be negative.")
            locked.tax_amount = dec_tax
        if service_charge is not None:
            dec_svc = _parse_decimal(service_charge, field_name='serviceCharge')
            if dec_svc < Decimal('0.00'):
                raise ValidationError("serviceCharge cannot be negative.")
            locked.service_charge = dec_svc
        if discount_amount is not None:
            dec_disc = _parse_decimal(discount_amount, field_name='discountAmount')
            if dec_disc < Decimal('0.00'):
                raise ValidationError("discountAmount cannot be negative.")
            locked.discount_amount = dec_disc

        locked.calculate_totals()
        now = timezone.now()
        locked.status = 'paid'
        locked.payment_method = str(payment_method or 'CASH').upper()[:32]
        locked.billed_at = now
        locked.closed_at = now
        locked.save(update_fields=['status', 'payment_method', 'billed_at', 'closed_at', 'updated_at'])

        if locked.table_id:
            cls._release_table_if_idle(locked.table)

        serialized = serialize_dining_order(locked)
        OperationalEventService.emit(
            organization=locked.organization,
            channel='dining',
            event_type='DINING_ORDER_PAID',
            entity_type='DiningOrder',
            entity_id=locked.id,
            payload=serialized,
            property_obj=locked.property,
        )
        emit_audit_event(
            action='DINING_ORDER_BILLED_DIRECT',
            resource_type='DiningOrder',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={'order_number': locked.order_number, 'total_amount': str(locked.total_amount), 'payment_method': locked.payment_method},
        )
        return locked, serialized

    @classmethod
    @transaction.atomic
    def post_order_to_folio(cls, organization, user, data, order_id=None):
        """
        Post a DiningOrder or POS dining check to a guest's room Folio via DepartmentBillingService.
        Strictly validates property scope and prevents duplicate folio billing.
        """
        room_number = data.get("roomNumber")
        folio_id = data.get("folioId")
        lookup_order_id = order_id or data.get("orderId")
        raw_order_number = data.get("orderNumber")
        idempotency_key = data.get("idempotencyKey") or data.get("idempotency_key")

        order = None
        if lookup_order_id:
            qs = DiningOrder.objects.for_user(user).select_related('table', 'property', 'billed_charge_event')
            try:
                uuid.UUID(str(lookup_order_id))
                order = qs.filter(id=lookup_order_id).first()
            except (ValueError, TypeError):
                order = qs.filter(order_number=lookup_order_id).first()
            if not order:
                raise ValidationError("Dining order not found or outside your authorized scope.")
        elif raw_order_number:
            order = DiningOrder.objects.for_user(user).select_related('table', 'property', 'billed_charge_event').filter(
                order_number=raw_order_number
            ).first()

        if order is not None:
            order = DiningOrder.objects.select_for_update().select_related('table', 'property', 'billed_charge_event').get(pk=order.pk)
            if not room_number and order.guest_room:
                room_number = order.guest_room
            if not folio_id and order.folio_id:
                folio_id = str(order.folio_id)

            # Duplicate-billing guard for existing DiningOrder records
            if order.billed_charge_event_id is not None:
                if idempotency_key and order.billed_charge_event.idempotency_key == idempotency_key:
                    return {
                        "success": True,
                        "duplicatePrevented": True,
                        "idempotent": True,
                        "orderId": str(order.id),
                        "folioId": str(order.folio_id),
                        "roomNumber": room_number,
                        "totalCharged": float(order.billed_charge_event.total_amount),
                        "orderNumber": order.order_number,
                        "eventId": order.billed_charge_event.event_id,
                        "message": f"Order {order.order_number} already posted to folio (idempotent replay).",
                    }
                raise ValidationError(f"Dining order {order.order_number} has already been billed to a folio.")
            if order.status in TERMINAL_ORDER_STATUSES or order.billed_at is not None:
                raise ValidationError(f"Dining order {order.order_number} has already been paid or closed.")

        if not room_number and not folio_id:
            raise ValidationError("roomNumber or folioId is required.")

        folio = DepartmentBillingService.resolve_open_folio(
            user,
            room_number=room_number,
            folio_id=folio_id,
            property_obj=order.property if order and order.property_id else None,
        )
        if not folio:
            return None

        if order is not None and order.property_id and folio.property_id != order.property_id:
            raise PermissionDenied("Guest folio belongs to a different property than this dining order.")

        # Compute authoritative amount/tip
        if order is not None and "amount" not in data:
            net_base = order.subtotal + order.service_charge - order.discount_amount
            amount = quantize_money(net_base, folio.currency)
            tip = quantize_money(order.tax_amount + _parse_decimal(data.get("tip", "0.00"), field_name="tip"), folio.currency)
        else:
            amount = quantize_money(_parse_decimal(data.get("amount", "0.00"), field_name="amount"), folio.currency)
            tip = quantize_money(_parse_decimal(data.get("tip", "0.00"), field_name="tip"), folio.currency)

        if amount <= Decimal('0.00'):
            raise ValidationError("amount must be greater than zero.")
        if tip < Decimal('0.00'):
            raise ValidationError("tip cannot be negative.")

        order_number = (
            order.order_number if order is not None else (raw_order_number or f"ORD-{uuid.uuid4().hex[:8].upper()}")
        )
        total = quantize_money(amount + tip, folio.currency)

        effective_idempotency = idempotency_key
        if not effective_idempotency and order is not None:
            effective_idempotency = f"dining-order-{order.id}"
        elif not effective_idempotency and raw_order_number:
            # Guard repeated un-keyed billing requests referencing the same external check number on a folio
            dup_exists = ChargeEvent.objects.filter(
                folio=folio,
                status='POSTED',
                description=f"Dining Check #{raw_order_number} (Food & Beverage + Gratuity)",
            ).exists()
            if dup_exists:
                raise ValidationError(f"Dining Check #{raw_order_number} has already been posted to this folio.")
            effective_idempotency = f"dining-check-{folio.id}-{raw_order_number}"

        event = DepartmentBillingService.post_department_charge(
            folio=folio,
            department='dining',
            description=f"Dining Check #{order_number} (Food & Beverage + Gratuity)",
            amount=amount,
            tax_amount=tip,
            outlet_code=data.get("outletCode", "POS_DINING"),
            posted_by=user,
            idempotency_key=effective_idempotency,
        )

        if order is not None:
            now = timezone.now()
            order.folio = folio
            order.billed_charge_event = event
            order.payment_method = 'ROOM_FOLIO'
            order.billed_at = now
            order.status = 'paid'
            order.closed_at = now
            order.save(update_fields=[
                'folio', 'billed_charge_event', 'payment_method', 'billed_at', 'status', 'closed_at', 'updated_at',
            ])
            if order.table_id:
                cls._release_table_if_idle(order.table)
            OperationalEventService.emit(
                organization=order.organization,
                channel='dining',
                event_type='DINING_ORDER_POSTED_TO_FOLIO',
                entity_type='DiningOrder',
                entity_id=order.id,
                payload=serialize_dining_order(order),
                property_obj=order.property or folio.property,
            )

        return {
            "success": True,
            "orderId": str(order.id) if order else None,
            "folioId": str(folio.id),
            "roomNumber": room_number,
            "totalCharged": float(total),
            "orderNumber": order_number,
            "eventId": event.event_id,
            "message": f"Successfully posted ${total:.2f} to Room {room_number} folio.",
        }
