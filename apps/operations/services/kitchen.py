"""Kitchen Display System (KDS) and KOT workflow service."""
import uuid
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from ..models import (
    DiningSection,
    DiningTable,
    MenuCategory,
    MenuItem,
    DiningOrder,
    DiningOrderItem,
    KitchenStation,
    KOTTicket,
    KOTItem,
)
from ..serializers import serialize_kitchen_station, serialize_kot_ticket
from .base import require_authorized_property
from .events import OperationalEventService


KOT_STATUS_TRANSITIONS = {
    'new': {'acknowledged', 'preparing', 'ready', 'completed', 'cancelled'},
    'acknowledged': {'preparing', 'ready', 'completed', 'cancelled'},
    'preparing': {'ready', 'completed', 'cancelled'},
    'ready': {'completed', 'cancelled'},
    'completed': set(),
    'cancelled': set(),
}

KOT_ITEM_STATUS_TRANSITIONS = {
    'pending': {'preparing', 'ready', 'completed', 'cancelled'},
    'preparing': {'ready', 'completed', 'cancelled'},
    'ready': {'completed', 'cancelled'},
    'completed': set(),
    'cancelled': set(),
}


class KitchenService:
    """Persistent POS -> KOT -> KDS workflow and kitchen display service."""

    @staticmethod
    def serialize_ticket(ticket):
        return serialize_kot_ticket(ticket)

    @staticmethod
    def serialize_station(station):
        return serialize_kitchen_station(station)

    @staticmethod
    def _sync_order_status_from_kots(order):
        """Keep DiningOrder status synchronized with its active KOT tickets."""
        from .dining import DiningOrderService
        DiningOrderService.sync_order_status_from_kots(order)

    @classmethod
    @transaction.atomic
    def create_tickets_for_order(cls, order, items_qs=None, priority='normal', server_name='Staff', special_instructions=''):
        """
        Route DiningOrderItems into station-specific KOTTickets cleanly inside an atomic block.
        Returns the list of created KOTTicket instances.
        """
        priority_val = (priority or 'normal').lower()
        if priority_val not in ('normal', 'high', 'urgent', 'vip'):
            priority_val = 'normal'

        order_items = list(items_qs if items_qs is not None else order.items.select_related('menu_item').filter(kot_ticket__isnull=True))
        if not order_items:
            raise ValidationError("At least one un-ticketed order item is required to create a KOT.")

        grouped = {}
        for item in order_items:
            st_code = (item.station or 'grill').lower()
            grouped.setdefault(st_code, []).append(item)

        tickets = []
        for st_code, station_items in grouped.items():
            station, created = KitchenStation.objects.get_or_create(
                organization=order.organization,
                code=st_code,
                defaults={
                    'name': st_code.title(),
                    'property': order.property,
                },
            )
            if not created and order.property and station.property_id is None:
                station.property = order.property
                station.save(update_fields=['property', 'updated_at'])

            ticket = KOTTicket.objects.create(
                organization=order.organization,
                property=order.property,
                ticket_number=f"KOT-{uuid.uuid4().hex[:6].upper()}",
                order=order,
                station=station,
                status='preparing',
                priority=priority_val,
                table_number=order.table.table_number if order.table_id else 'T-01',
                server_name=server_name,
                guest_count=order.guest_count,
                special_instructions=special_instructions or '',
            )
            for oi in station_items:
                oi.kot_ticket = ticket
                oi.status = 'preparing'
                oi.save(update_fields=['kot_ticket', 'status', 'updated_at'])
                KOTItem.objects.create(
                    organization=order.organization,
                    kot_ticket=ticket,
                    order_item=oi,
                    quantity=oi.quantity,
                    special_instructions=oi.special_instructions,
                    status='preparing',
                    started_at=timezone.now(),
                )
            tickets.append(ticket)

            serialized = cls.serialize_ticket(ticket)
            OperationalEventService.emit(
                organization=order.organization,
                channel='kot',
                event_type='KOT_ORDER_FIRED',
                entity_type='KOTTicket',
                entity_id=ticket.id,
                payload=serialized,
                property_obj=order.property,
            )

        if order.status == 'draft':
            order.status = 'sent'
            order.sent_to_kitchen_at = order.sent_to_kitchen_at or timezone.now()
            order.save(update_fields=['status', 'sent_to_kitchen_at', 'updated_at'])

        return tickets

    @classmethod
    @transaction.atomic
    def create_kot(cls, organization, user, data, request=None):
        """
        Backward-compatible direct POS -> KOT entry point (`/api/v1/dining/orders/kot/` and `/api/v1/kot/orders/`).
        Routes items by station, enforces authorized property scope, and emits real-time events.
        """
        prop = require_authorized_property(
            organization,
            user,
            property_id=data.get("propertyId"),
            request=request,
        )
        table_number = data.get("tableNumber") or data.get("tableId") or "T-01"
        default_station = (data.get("station") or "grill").lower()
        server_name = data.get("serverName") or (user.full_name if user and hasattr(user, 'full_name') else "Staff")
        guest_count = int(data.get("guestCount") or 2)
        room_number = data.get("roomNumber", "")
        items_data = data.get("items") or []
        priority = (data.get("priority") or "normal").lower()
        if priority not in ('normal', 'high', 'urgent', 'vip'):
            priority = 'normal'

        if not items_data:
            raise ValidationError("At least one menu item is required to create a KOT.")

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
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Table belongs to another property.")
        if table.status == 'available':
            table.status = 'occupied'
            table.save(update_fields=['status', 'updated_at'])

        order = DiningOrder.objects.create(
            organization=organization,
            property=prop or table.property,
            order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
            table=table,
            guest_count=guest_count,
            server=user if user and getattr(user, 'is_authenticated', False) else None,
            status='sent',
            guest_room=room_number,
            guest_name=data.get("guestName", ""),
            special_instructions=data.get("specialInstructions", ""),
            sent_to_kitchen_at=timezone.now(),
        )

        default_cat, _ = MenuCategory.objects.get_or_create(
            organization=organization,
            code='mains',
            defaults={'name': 'Mains', 'property': order.property},
        )

        created_items = []
        for idx, it in enumerate(items_data):
            menu_item = None
            raw_menu_id = it.get("menuItemId")
            if raw_menu_id:
                try:
                    menu_item = MenuItem.objects.for_user(user).filter(organization=organization, id=raw_menu_id).first()
                except (ValueError, ValidationError):
                    menu_item = None
            if not menu_item:
                item_name = it.get("name") or f"Menu Dish #{idx + 1}"
                menu_item = MenuItem.objects.filter(organization=organization, name=item_name).first()
                if not menu_item:
                    slug = f"{item_name[:40].lower().replace(' ', '-')}-{uuid.uuid4().hex[:4]}"
                    menu_item = MenuItem.objects.create(
                        organization=organization,
                        property=order.property,
                        name=item_name,
                        code=slug,
                        category=default_cat,
                        price=Decimal(str(it.get("price") or 25.00)),
                        station=(it.get("station") or default_station)[:20],
                    )
            qty = int(it.get("quantity") or 1)
            if qty < 1:
                raise ValidationError("Item quantity must be at least 1.")
            item_station = (it.get("station") or menu_item.station or default_station)[:20]
            order_item = DiningOrderItem.objects.create(
                organization=organization,
                order=order,
                menu_item=menu_item,
                quantity=qty,
                unit_price=menu_item.price,
                special_instructions=it.get("specialInstructions", ""),
                status='preparing',
                station=item_station,
            )
            created_items.append(order_item)

        order.calculate_totals()
        tickets = cls.create_tickets_for_order(
            order,
            items_qs=created_items,
            priority=priority,
            server_name=server_name,
            special_instructions=data.get("specialInstructions", ""),
        )
        primary_ticket = tickets[0]
        serialized = cls.serialize_ticket(primary_ticket)
        if len(tickets) > 1:
            serialized["additionalTicketIds"] = [str(t.id) for t in tickets[1:]]
        return primary_ticket, serialized

    @classmethod
    @transaction.atomic
    def transition_ticket_status(cls, ticket, new_status=None, priority=None, actor=None):
        """Enforce valid KOT status transitions and propagate preparation state to DiningOrder."""
        locked = KOTTicket.objects.select_for_update().select_related('order', 'station', 'property').get(pk=ticket.pk)

        if new_status:
            target = str(new_status).lower()
            valid_choices = {c[0] for c in KOTTicket.STATUS_CHOICES}
            if target not in valid_choices:
                raise ValidationError(f"Unsupported KOT status '{new_status}'.")
            if target != locked.status:
                allowed = KOT_STATUS_TRANSITIONS.get(locked.status, set())
                if target not in allowed:
                    raise ValidationError(
                        f"Cannot transition KOT ticket from '{locked.status}' to '{target}'."
                    )
                locked.status = target
                now = timezone.now()
                if target == 'acknowledged' and not locked.acknowledged_at:
                    locked.acknowledged_at = now
                    locked.acknowledged_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
                elif target == 'completed':
                    if not locked.completed_at:
                        locked.completed_at = now
                        locked.completed_by = actor if actor and getattr(actor, 'is_authenticated', False) else None

                # Cascade item preparation state for non-cancelled items
                active_kot_items = locked.items.select_related('order_item').exclude(status='cancelled')
                for kitem in active_kot_items:
                    if target in ('preparing', 'ready', 'completed'):
                        kitem.status = target
                        if target == 'preparing' and not kitem.started_at:
                            kitem.started_at = now
                        elif target in ('ready', 'completed') and not kitem.completed_at:
                            kitem.completed_at = now
                            kitem.prepared_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
                        kitem.save()

                        oi = kitem.order_item
                        oi.status = 'served' if target == 'completed' else target
                        if target in ('ready', 'completed') and not oi.prepared_at:
                            oi.prepared_at = now
                            oi.prepared_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
                        if target == 'completed' and not oi.served_at:
                            oi.served_at = now
                        oi.save()

        if priority:
            prio_val = str(priority).lower()
            if prio_val not in ('normal', 'high', 'urgent', 'vip'):
                raise ValidationError(f"Unsupported KOT priority '{priority}'.")
            locked.priority = prio_val

        locked.save()
        if locked.order_id:
            cls._sync_order_status_from_kots(locked.order)

        serialized = cls.serialize_ticket(locked)
        OperationalEventService.emit(
            organization=locked.organization,
            channel='kot',
            event_type='KOT_STATUS_CHANGED',
            entity_type='KOTTicket',
            entity_id=locked.id,
            payload=serialized,
            property_obj=locked.property,
        )
        return locked, serialized

    @classmethod
    @transaction.atomic
    def update_item_status(cls, ticket, item_id, new_status='ready', actor=None):
        """Update an individual KOTItem status and roll up status to KOTTicket and DiningOrder."""
        locked = KOTTicket.objects.select_for_update().select_related('order', 'station', 'property').get(pk=ticket.pk)
        target = str(new_status or 'ready').lower()
        valid_choices = {c[0] for c in KOTItem.STATUS_CHOICES}
        if target not in valid_choices:
            raise ValidationError(f"Unsupported KOT item status '{new_status}'.")

        try:
            parsed_item_id = uuid.UUID(str(item_id))
            kot_item = locked.items.select_for_update().filter(id=parsed_item_id).first()
            if not kot_item:
                kot_item = locked.items.select_for_update().filter(order_item__menu_item_id=parsed_item_id).first()
        except (ValueError, TypeError):
            kot_item = None

        if not kot_item:
            raise ValidationError("KOT item not found on this ticket.")

        if target != kot_item.status:
            allowed = KOT_ITEM_STATUS_TRANSITIONS.get(kot_item.status, set())
            if target not in allowed:
                raise ValidationError(
                    f"Cannot transition KOT item from '{kot_item.status}' to '{target}'."
                )
            now = timezone.now()
            kot_item.status = target
            if target == 'preparing' and not kot_item.started_at:
                kot_item.started_at = now
            elif target in ('ready', 'completed'):
                kot_item.completed_at = kot_item.completed_at or now
                kot_item.prepared_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
            kot_item.save()

            oi = kot_item.order_item
            oi.status = 'served' if target == 'completed' else target
            if target in ('ready', 'completed') and not oi.prepared_at:
                oi.prepared_at = now
                oi.prepared_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
            if target == 'completed' and not oi.served_at:
                oi.served_at = now
            oi.save()

        # Roll up ticket status automatically from remaining items
        item_statuses = list(locked.items.values_list('status', flat=True))
        active_statuses = [s for s in item_statuses if s != 'cancelled']
        if not active_statuses and item_statuses:
            locked.status = 'cancelled'
        elif active_statuses and all(s == 'completed' for s in active_statuses):
            locked.status = 'completed'
            locked.completed_at = locked.completed_at or timezone.now()
            locked.completed_by = actor if actor and getattr(actor, 'is_authenticated', False) else None
        elif active_statuses and all(s in ('ready', 'completed') for s in active_statuses):
            locked.status = 'ready'
        elif any(s == 'preparing' for s in active_statuses) and locked.status in ('new', 'acknowledged'):
            locked.status = 'preparing'
        locked.save()

        if locked.order_id:
            if target == 'cancelled':
                locked.order.calculate_totals()
            cls._sync_order_status_from_kots(locked.order)

        serialized = cls.serialize_ticket(locked)
        OperationalEventService.emit(
            organization=locked.organization,
            channel='kot',
            event_type='KOT_ITEM_STATUS_CHANGED',
            entity_type='KOTTicket',
            entity_id=locked.id,
            payload=serialized,
            property_obj=locked.property,
        )
        return locked, serialized

    @classmethod
    @transaction.atomic
    def cancel_ticket(cls, ticket, reason='Cancelled by kitchen', actor=None):
        """Cancel a KOT ticket, cancel open items, recalculate order totals, and broadcast event."""
        locked = KOTTicket.objects.select_for_update().select_related('order', 'station', 'property').get(pk=ticket.pk)
        if locked.status in ('completed', 'cancelled'):
            raise ValidationError(f"Cannot cancel KOT ticket with status '{locked.status}'.")

        locked.status = 'cancelled'
        locked.special_instructions = f"{locked.special_instructions}\n[CANCELLED: {reason}]".strip()
        locked.save(update_fields=['status', 'special_instructions', 'updated_at'])

        for kitem in locked.items.select_related('order_item').exclude(status='completed'):
            kitem.status = 'cancelled'
            kitem.save(update_fields=['status', 'updated_at'])
            oi = kitem.order_item
            oi.status = 'cancelled'
            oi.save(update_fields=['status', 'updated_at'])

        if locked.order_id:
            locked.order.calculate_totals()
            cls._sync_order_status_from_kots(locked.order)

        serialized = cls.serialize_ticket(locked)
        OperationalEventService.emit(
            organization=locked.organization,
            channel='kot',
            event_type='KOT_CANCELLED',
            entity_type='KOTTicket',
            entity_id=locked.id,
            payload=serialized,
            property_obj=locked.property,
        )
        return locked, serialized


# Backward-compatible service name alias
KOTService = KitchenService
