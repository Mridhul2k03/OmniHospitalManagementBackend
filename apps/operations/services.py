"""
Service layer for persistent Operations modules:
- Dining POS & KOT/KDS (with durable OperationalEvent outbox + WebSocket broadcast)
- Housekeeping (with authoritative Room.status transitions)
- Maintenance (with MaintenanceLog & Room maintenance blocking)
- Inventory & Procurement (with StockMovement ledger)
"""
import logging
import uuid
from decimal import Decimal
from django.db import transaction, models
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.properties.models import Property
from apps.rooms.models import Room
from .models import (
    DiningSection, DiningTable, MenuCategory, MenuItem, DiningOrder, DiningOrderItem,
    KitchenStation, KOTTicket, KOTItem,
    HousekeepingTaskType, HousekeepingTask, LostAndFoundItem,
    MaintenanceCategory, MaintenanceTicket, MaintenanceLog,
    StockCategory, StockItem, StockMovement, PurchaseOrder, PurchaseOrderItem,
    OperationalEvent,
)

logger = logging.getLogger(__name__)


def resolve_user_organization(request):
    """Resolve authoritative organization from tenant context or authenticated user."""
    org = getattr(request, 'tenant', None) or getattr(request, 'organization', None)
    if not org and request.user and request.user.is_authenticated:
        org = getattr(request.user, 'organization', None)
    return org


def resolve_property(organization, property_id=None):
    """Resolve a property belonging to the given organization."""
    if not organization:
        return None
    qs = Property.objects.filter(organization=organization)
    if property_id:
        return qs.filter(id=property_id).first()
    return qs.first()


class OperationalEventService:
    """Persists operational events in PostgreSQL before broadcasting via Channels."""

    @staticmethod
    def emit(organization, channel, event_type, entity_type='', entity_id='', payload=None, property_obj=None):
        if not organization:
            return None

        payload = payload or {}
        with transaction.atomic():
            last_seq = (
                OperationalEvent.objects.select_for_update()
                .filter(organization=organization)
                .aggregate(max_seq=models.Max('sequence_number'))['max_seq']
                or 0
            )
            event = OperationalEvent.objects.create(
                organization=organization,
                property=property_obj,
                sequence_number=last_seq + 1,
                channel=channel,
                event_type=event_type,
                entity_type=entity_type,
                entity_id=str(entity_id) if entity_id else '',
                payload=payload,
            )

            def _broadcast():
                try:
                    from asgiref.sync import async_to_sync
                    from channels.layers import get_channel_layer
                    channel_layer = get_channel_layer()
                    if not channel_layer:
                        return
                    envelope = {
                        "type": "broadcast.message",
                        "channel": channel,
                        "payload": {
                            "eventId": str(event.id),
                            "sequenceNumber": event.sequence_number,
                            "event": event_type,
                            "data": payload,
                        },
                    }
                    async_to_sync(channel_layer.group_send)(f"notifications_{organization.id}", envelope)
                    if property_obj:
                        async_to_sync(channel_layer.group_send)(f"{channel}_{property_obj.id}", envelope)
                except Exception as exc:
                    logger.warning("WebSocket broadcast failed (event %s persisted): %s", event.id, exc)

            transaction.on_commit(_broadcast)
            return event


class KOTService:
    """Persistent POS -> KOT -> KDS workflow service."""

    @staticmethod
    @transaction.atomic
    def create_kot(organization, user, data):
        table_number = data.get("tableNumber") or data.get("tableId") or "T-01"
        station_code = (data.get("station") or "grill").lower()
        server_name = data.get("serverName") or (user.full_name if user and hasattr(user, 'full_name') else "Staff")
        guest_count = int(data.get("guestCount") or 2)
        room_number = data.get("roomNumber", "")
        items_data = data.get("items") or []
        priority = (data.get("priority") or "normal").lower()
        if priority not in ('normal', 'high', 'urgent', 'vip'):
            priority = 'normal'

        section, _ = DiningSection.objects.get_or_create(
            organization=organization,
            code='main-dining',
            defaults={'name': 'Main Dining Hall'}
        )
        table, _ = DiningTable.objects.get_or_create(
            organization=organization,
            table_number=table_number,
            defaults={'section': section, 'status': 'occupied'}
        )
        if table.status == 'available':
            table.status = 'occupied'
            table.save(update_fields=['status', 'updated_at'])

        station, _ = KitchenStation.objects.get_or_create(
            organization=organization,
            code=station_code,
            defaults={'name': station_code.title()}
        )

        order = DiningOrder.objects.create(
            organization=organization,
            order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
            table=table,
            guest_count=guest_count,
            server=user if user and user.is_authenticated else None,
            status='sent',
            guest_room=room_number,
            sent_to_kitchen_at=timezone.now(),
        )

        ticket = KOTTicket.objects.create(
            organization=organization,
            ticket_number=f"KOT-{uuid.uuid4().hex[:6].upper()}",
            order=order,
            station=station,
            status='preparing',
            priority=priority,
            table_number=table_number,
            server_name=server_name,
            guest_count=guest_count,
        )

        default_cat, _ = MenuCategory.objects.get_or_create(
            organization=organization,
            code='mains',
            defaults={'name': 'Mains'}
        )

        if not items_data:
            items_data = [{"name": "Wagyu Ribeye Steak (8oz)", "quantity": 1, "station": station_code, "price": 85.00}]

        for idx, it in enumerate(items_data):
            menu_item = None
            raw_menu_id = it.get("menuItemId")
            if raw_menu_id:
                try:
                    menu_item = MenuItem.objects.filter(organization=organization, id=raw_menu_id).first()
                except (ValueError, ValidationError):
                    menu_item = None
            if not menu_item:
                item_name = it.get("name") or f"Menu Dish #{idx + 1}"
                slug = f"{item_name[:40].lower().replace(' ', '-')}-{uuid.uuid4().hex[:4]}"
                menu_item = MenuItem.objects.filter(organization=organization, name=item_name).first()
                if not menu_item:
                    menu_item = MenuItem.objects.create(
                        organization=organization,
                        name=item_name,
                        code=slug,
                        category=default_cat,
                        price=Decimal(str(it.get("price") or 25.00)),
                        station=(it.get("station") or station_code)[:20],
                    )
            order_item = DiningOrderItem.objects.create(
                organization=organization,
                order=order,
                menu_item=menu_item,
                quantity=int(it.get("quantity") or 1),
                unit_price=menu_item.price,
                special_instructions=it.get("specialInstructions", ""),
                status='preparing',
                station=menu_item.station,
                kot_ticket=ticket,
            )
            KOTItem.objects.create(
                organization=organization,
                kot_ticket=ticket,
                order_item=order_item,
                quantity=order_item.quantity,
                special_instructions=order_item.special_instructions,
                status='preparing',
            )

        order.calculate_totals()
        serialized = KOTService.serialize_ticket(ticket)
        prop = resolve_property(organization, data.get("propertyId"))
        OperationalEventService.emit(
            organization=organization,
            channel='kot',
            event_type='KOT_ORDER_FIRED',
            entity_type='KOTTicket',
            entity_id=ticket.id,
            payload=serialized,
            property_obj=prop,
        )
        return ticket, serialized

    @staticmethod
    def serialize_ticket(ticket):
        items = ticket.items.select_related('order_item__menu_item').all()
        return {
            "id": str(ticket.id),
            "ticketNumber": ticket.ticket_number,
            "orderId": str(ticket.order_id),
            "tableNumber": ticket.table_number,
            "roomNumber": ticket.order.guest_room if ticket.order else "",
            "station": ticket.station.code if ticket.station else "grill",
            "status": ticket.status,
            "priority": ticket.priority,
            "serverName": ticket.server_name,
            "guestCount": ticket.guest_count,
            "items": [
                {
                    "id": str(it.id),
                    "itemId": str(it.id),
                    "menuItemId": str(it.order_item.menu_item_id),
                    "name": it.order_item.menu_item.name,
                    "quantity": it.quantity,
                    "specialInstructions": it.special_instructions,
                    "station": it.order_item.station,
                    "status": it.status,
                }
                for it in items
            ],
            "createdAt": ticket.created_at.isoformat() if ticket.created_at else None,
        }


class HousekeepingService:
    """Authoritative Housekeeping task & Room status synchronization."""

    TASK_TO_ROOM_STATUS = {
        'dirty': 'DIRTY',
        'assigned': 'DIRTY',
        'cleaning_started': 'CLEANING',
        'cleaning_completed': 'INSPECTION',
        'inspection': 'INSPECTION',
        'inspected_passed': 'AVAILABLE',
        'ready': 'AVAILABLE',
        'inspected_failed': 'DIRTY',
    }

    @staticmethod
    @transaction.atomic
    def update_task_status(task, new_status, notes=None, checklist=None):
        task = HousekeepingTask.objects.select_for_update().get(pk=task.pk)
        if new_status:
            task.status = new_status
            if new_status == 'cleaning_started' and not task.started_at:
                task.started_at = timezone.now()
            elif new_status in ('cleaning_completed', 'inspected_passed', 'ready') and not task.completed_at:
                task.completed_at = timezone.now()
            elif new_status in ('inspected_passed', 'inspected_failed'):
                task.inspected_at = timezone.now()

        if notes is not None:
            task.inspection_notes = notes
        if isinstance(checklist, list):
            task.checklist = checklist
        elif isinstance(checklist, dict) and isinstance(task.checklist, list):
            for item in task.checklist:
                if item.get('id') in checklist:
                    item['completed'] = bool(checklist[item['id']])

        mapped_room_status = HousekeepingService.TASK_TO_ROOM_STATUS.get(task.status)
        if mapped_room_status and task.room_id:
            room = Room.objects.select_for_update().get(pk=task.room_id)
            if room.status != 'OCCUPIED':
                task.room_status_before = room.status
                room.status = mapped_room_status
                room.save(update_fields=['status'])
                task.room_status_after = mapped_room_status

        task.save()
        return task


class InventoryService:
    """Auditable StockMovement ledger & PurchaseOrder management."""

    @staticmethod
    @transaction.atomic
    def adjust_stock(organization, item_id, new_stock=None, delta=None, reason='Manual adjustment', user=None):
        item = StockItem.objects.select_for_update().filter(organization=organization, id=item_id).first()
        if not item:
            return None

        if new_stock is not None:
            target = Decimal(str(new_stock))
            if target < Decimal('0.00'):
                raise ValidationError("Stock cannot be negative.")
            change = target - item.current_stock
            item.current_stock = target
            m_type = 'ADJUSTMENT'
        elif delta is not None:
            change = Decimal(str(delta))
            target = item.current_stock + change
            if target < Decimal('0.00'):
                raise ValidationError("Insufficient stock.")
            item.current_stock = target
            m_type = 'IN' if change >= 0 else 'OUT'
        else:
            return item

        item.sync_status()
        item.save(update_fields=['current_stock', 'status', 'updated_at'])

        StockMovement.objects.create(
            organization=organization,
            stock_item=item,
            movement_type=m_type,
            quantity=abs(change),
            balance_after=item.current_stock,
            reason=reason,
            performed_by=user if user and user.is_authenticated else None,
        )
        return item
