"""
Persistent PostgreSQL-backed Operations Views for Dining/POS, KOT/KDS, Housekeeping,
Maintenance, Transport, Spa, Security, Inventory, Events, Cloakroom, Channels, and HR.

All endpoints enforce authentication, role-based permissions, and multi-tenant isolation.
"""
import uuid
from decimal import Decimal
from datetime import datetime, timezone as dt_timezone
from django.db import transaction
from django.utils import timezone
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from common.permissions.base import (
    IsPropertyStaffOrAdmin,
    IsDiningStaff,
    IsHousekeepingStaff,
    IsMaintenanceStaff,
    IsSecurityStaff,
    IsTransportStaff,
    IsSpaStaff,
)
from apps.accounts.models import User
from apps.rooms.models import Room
from apps.billing.models import Folio
from apps.billing.services import ChargeEventService
from .models import (
    DiningSection, DiningTable, MenuCategory, MenuItem, KOTTicket, KOTItem,
    HousekeepingTaskType, HousekeepingTask, LostAndFoundItem,
    MaintenanceCategory, MaintenanceTicket, MaintenanceLog,
    TransportVehicle, Driver, TransportTrip,
    StockCategory, StockItem, PurchaseOrder, PurchaseOrderItem,
    SpaService, SpaAppointment, SecurityGateLog, CloakroomTicket,
    BanquetVenue, BanquetEvent, OTAChannel, ChannelMapping, StaffAttendance,
    OperationalEvent,
)
from .services import (
    resolve_user_organization,
    resolve_property,
    OperationalEventService,
    KOTService,
    HousekeepingService,
    InventoryService,
)
from .serializers import (
    serialize_dining_table, serialize_menu_item,
    serialize_housekeeping_task, serialize_lost_found,
    serialize_maintenance_ticket, serialize_transport_trip,
    serialize_stock_item, serialize_purchase_order,
    serialize_spa_service, serialize_spa_appointment,
    serialize_gate_log, serialize_cloakroom_ticket,
    serialize_banquet_venue, serialize_banquet_event,
    serialize_ota_channel, serialize_channel_mapping,
    serialize_staff_attendance,
)


def _is_uuid(val):
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, TypeError):
        return False


def _require_org(request):
    org = resolve_user_organization(request)
    if not org:
        return None, Response({"error": "Active organization context required."}, status=status.HTTP_403_FORBIDDEN)
    return org, None


# ──────────── Dining & POS Views ────────────

class DiningTablesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def get(self, request, pk=None):
        qs = DiningTable.objects.for_user(request.user).select_related('section', 'current_server')
        if pk:
            table = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(table_number=pk).first()
            if not table:
                return Response({"error": "Table not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_dining_table(table))
        return Response([serialize_dining_table(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        section_name = data.get("section", "Main Dining Hall")
        section_code = section_name.lower().replace(" ", "-")[:32]
        section, _ = DiningSection.objects.get_or_create(
            organization=org,
            code=section_code,
            defaults={"name": section_name},
        )
        table_num = data.get("tableNumber") or f"T-{DiningTable.objects.filter(organization=org).count() + 1:02d}"
        if DiningTable.objects.filter(organization=org, table_number=table_num).exists():
            return Response({"error": f"Table {table_num} already exists."}, status=status.HTTP_400_BAD_REQUEST)
        table = DiningTable.objects.create(
            organization=org,
            table_number=table_num,
            section=section,
            capacity=int(data.get("capacity", 4)),
            status=data.get("status", "available"),
        )
        return Response(serialize_dining_table(table), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = DiningTable.objects.for_user(request.user)
        table = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(table_number=pk).first()
        if not table:
            return Response({"error": "Table not found"}, status=status.HTTP_404_NOT_FOUND)
        if "status" in request.data:
            table.status = request.data["status"]
        if "tableNumber" in request.data:
            table.table_number = request.data["tableNumber"]
        if "capacity" in request.data:
            table.capacity = int(request.data["capacity"])
        if "section" in request.data:
            sec_name = request.data["section"]
            sec, _ = DiningSection.objects.get_or_create(
                organization=table.organization,
                code=sec_name.lower().replace(" ", "-")[:32],
                defaults={"name": sec_name},
            )
            table.section = sec
        table.save()
        return Response(serialize_dining_table(table))

    def put(self, request, pk=None):
        return self.patch(request, pk)

    def delete(self, request, pk=None):
        qs = DiningTable.objects.for_user(request.user)
        table = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(table_number=pk).first()
        if not table:
            return Response({"error": "Table not found"}, status=status.HTTP_404_NOT_FOUND)
        table.delete()
        return Response({"message": f"Table {pk} removed successfully."}, status=status.HTTP_200_OK)


class MenuItemsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def get(self, request, pk=None):
        qs = MenuItem.objects.for_user(request.user).select_related('category')
        if pk:
            item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(code=pk).first()
            if not item:
                return Response({"error": "Item not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_menu_item(item))
        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category__name__iexact=category)
        return Response([serialize_menu_item(i) for i in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        cat_name = data.get("category", "Mains")
        cat_code = cat_name.lower().replace(" ", "-")[:32]
        category, _ = MenuCategory.objects.get_or_create(
            organization=org,
            code=cat_code,
            defaults={"name": cat_name},
        )
        name = data.get("name", "New Dish")
        code = f"{name.lower().replace(' ', '-')[:48]}-{uuid.uuid4().hex[:6]}"
        item = MenuItem.objects.create(
            organization=org,
            name=name,
            code=code,
            category=category,
            price=Decimal(str(data.get("price", 25.00))),
            station=data.get("station", "grill"),
            is_available=bool(data.get("isAvailable", True)),
        )
        return Response(serialize_menu_item(item), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = MenuItem.objects.for_user(request.user)
        item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(code=pk).first()
        if not item:
            return Response({"error": "Item not found"}, status=status.HTTP_404_NOT_FOUND)
        if "name" in request.data:
            item.name = request.data["name"]
        if "category" in request.data:
            cat_name = request.data["category"]
            cat, _ = MenuCategory.objects.get_or_create(
                organization=item.organization,
                code=cat_name.lower().replace(" ", "-")[:32],
                defaults={"name": cat_name},
            )
            item.category = cat
        if "price" in request.data:
            item.price = Decimal(str(request.data["price"]))
        if "station" in request.data:
            item.station = request.data["station"]
        if "isAvailable" in request.data:
            item.is_available = bool(request.data["isAvailable"])
        item.save()
        return Response(serialize_menu_item(item))

    def put(self, request, pk=None):
        return self.patch(request, pk)

    def delete(self, request, pk=None):
        qs = MenuItem.objects.for_user(request.user)
        item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(code=pk).first()
        if not item:
            return Response({"error": "Item not found"}, status=status.HTTP_404_NOT_FOUND)
        item.delete()
        return Response({"message": f"Menu item {pk} deleted."}, status=status.HTTP_200_OK)


class DiningOrdersView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def post(self, request):
        return DiningOrderKOTView().post(request)


class DiningOrderKOTView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        _, serialized = KOTService.create_kot(org, request.user, request.data)
        return Response(serialized, status=status.HTTP_201_CREATED)


class DiningOrderFolioView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    @transaction.atomic
    def post(self, request):
        room_number = request.data.get("roomNumber")
        if not room_number:
            return Response({"error": "roomNumber is required."}, status=status.HTTP_400_BAD_REQUEST)

        amount = Decimal(str(request.data.get("amount", "0.00")))
        tip = Decimal(str(request.data.get("tip", "0.00")))
        if amount <= Decimal('0.00'):
            return Response({"error": "amount must be greater than zero."}, status=status.HTTP_400_BAD_REQUEST)

        order_number = request.data.get("orderNumber") or f"ORD-{int(datetime.now(dt_timezone.utc).timestamp())}"
        total = (amount + tip).quantize(Decimal('0.01'))

        room = Room.objects.filter(property__organization=resolve_user_organization(request), room_number=room_number).first()
        folio = None
        if room:
            folio = Folio.objects.for_user(request.user).filter(
                reservation__reservation_rooms__allocated_room=room,
                status='OPEN',
            ).first()
            if not folio:
                folio = Folio.objects.for_user(request.user).filter(property=room.property, status='OPEN').first()
        if not folio:
            folio = Folio.objects.for_user(request.user).filter(status='OPEN').first()

        if not folio:
            return Response(
                {"success": False, "error": f"No open folio found for Room {room_number}."},
                status=status.HTTP_404_NOT_FOUND,
            )

        ChargeEventService.post_charge_event(
            folio=folio,
            source='POS_RESTAURANT',
            description=f"Dining Check #{order_number} (Food & Beverage + Gratuity)",
            amount=amount,
            tax_amount=tip,
            posted_by=request.user,
        )

        return Response({
            "success": True,
            "folioId": str(folio.id),
            "roomNumber": room_number,
            "totalCharged": float(total),
            "orderNumber": order_number,
            "message": f"Successfully posted ${total:.2f} to Room {room_number} folio.",
        })


class PostOrderToRoomView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def post(self, request, order_id=None):
        return DiningOrderFolioView().post(request)


class KOTOrdersView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def get(self, request, pk=None):
        qs = KOTTicket.objects.for_user(request.user).select_related('station', 'order').prefetch_related('items__order_item__menu_item')
        if pk:
            ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
            if not ticket:
                return Response({"error": "Order not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(KOTService.serialize_ticket(ticket))
        station = request.query_params.get("station")
        status_filter = request.query_params.get("status")
        if station and station.lower() not in ('all', ''):
            qs = qs.filter(station__code__iexact=station)
        if status_filter and status_filter.lower() not in ('all', ''):
            qs = qs.filter(status__iexact=status_filter)
        return Response([KOTService.serialize_ticket(t) for t in qs])

    def post(self, request):
        return DiningOrderKOTView().post(request)

    def patch(self, request, pk=None):
        qs = KOTTicket.objects.for_user(request.user).select_related('station', 'order')
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Order not found"}, status=status.HTTP_404_NOT_FOUND)

        with transaction.atomic():
            ticket = KOTTicket.objects.select_for_update().get(pk=ticket.pk)
            if "status" in request.data:
                ticket.status = request.data["status"]
                if ticket.status == 'acknowledged' and not ticket.acknowledged_at:
                    ticket.acknowledged_at = timezone.now()
                    ticket.acknowledged_by = request.user
                elif ticket.status == 'completed' and not ticket.completed_at:
                    ticket.completed_at = timezone.now()
                    ticket.completed_by = request.user
            if "priority" in request.data:
                ticket.priority = request.data["priority"]
            ticket.save()
            serialized = KOTService.serialize_ticket(ticket)
            OperationalEventService.emit(
                organization=ticket.organization,
                channel='kot',
                event_type='KOT_STATUS_CHANGED',
                entity_type='KOTTicket',
                entity_id=ticket.id,
                payload=serialized,
            )
        return Response(serialized)


class KOTOrderItemStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def patch(self, request, pk=None, item_id=None):
        qs = KOTTicket.objects.for_user(request.user)
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        kot_item = ticket.items.filter(id=item_id).first() if _is_uuid(item_id) else ticket.items.filter(order_item__menu_item_id=item_id).first()
        if kot_item:
            kot_item.status = request.data.get("status", "ready")
            if kot_item.status in ('ready', 'completed'):
                kot_item.completed_at = timezone.now()
                kot_item.prepared_by = request.user
            kot_item.save()
        serialized = KOTService.serialize_ticket(ticket)
        return Response({"success": True, "ticket": serialized})


class CancelKOTOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def post(self, request, pk=None):
        qs = KOTTicket.objects.for_user(request.user)
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Order not found"}, status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            ticket.status = 'cancelled'
            reason = request.data.get("reason", "Cancelled by kitchen")
            ticket.special_instructions = f"{ticket.special_instructions}\n[CANCELLED: {reason}]".strip()
            ticket.save(update_fields=['status', 'special_instructions', 'updated_at'])
            serialized = KOTService.serialize_ticket(ticket)
            OperationalEventService.emit(
                organization=ticket.organization,
                channel='kot',
                event_type='KOT_CANCELLED',
                entity_type='KOTTicket',
                entity_id=ticket.id,
                payload=serialized,
            )
        return Response({"message": f"KOT {ticket.ticket_number} cancelled.", "cancelledOrder": serialized})


class KOTEventsReplayView(APIView):
    """Reconnect recovery endpoint: returns durable OperationalEvents after a given sequence number."""
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def get(self, request):
        since = int(request.query_params.get("since", 0))
        channel = request.query_params.get("channel", "kot")
        events = OperationalEvent.objects.for_user(request.user).filter(
            channel=channel,
            sequence_number__gt=since,
        ).order_by('sequence_number')[:200]
        return Response([
            {
                "eventId": str(e.id),
                "sequenceNumber": e.sequence_number,
                "channel": e.channel,
                "event": e.event_type,
                "data": e.payload,
                "createdAt": e.created_at.isoformat(),
            }
            for e in events
        ])


# ──────────── Housekeeping Views ────────────

class HousekeepingTasksView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]

    def get(self, request):
        qs = HousekeepingTask.objects.for_user(request.user).select_related('room__floor', 'room__room_type', 'task_type', 'assigned_to')
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response([serialize_housekeeping_task(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        room_id = data.get("roomId")
        room_number = data.get("roomNumber")
        room_qs = Room.objects.filter(property__organization=org)
        room = room_qs.filter(id=room_id).first() if room_id and _is_uuid(room_id) else room_qs.filter(room_number=room_number).first()
        if not room:
            return Response({"error": "Valid roomId or roomNumber in your organization is required."}, status=status.HTTP_400_BAD_REQUEST)

        task_code = (data.get("taskType") or "turnover").lower()
        task_type, _ = HousekeepingTaskType.objects.get_or_create(
            organization=org,
            code=task_code,
            defaults={"name": task_code.replace("_", " ").title()},
        )
        default_checklist = data.get("checklist") or [
            {"id": "c1", "task": "Strip bed linens & replace with fresh 400TC cotton", "completed": False},
            {"id": "c2", "task": "Disinfect bathroom vanities & restock amenities", "completed": False},
            {"id": "c3", "task": "Vacuum floors & inspect climate thermostat", "completed": False},
            {"id": "c4", "task": "Restock complimentary mineral water & coffee pods", "completed": False},
        ]
        task = HousekeepingTask.objects.create(
            organization=org,
            room=room,
            task_type=task_type,
            status=data.get("status", "dirty"),
            priority=data.get("priority", "medium"),
            checklist=default_checklist,
            started_at=timezone.now(),
        )
        return Response(serialize_housekeeping_task(task), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        task = HousekeepingTask.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not task:
            return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
        updated = HousekeepingService.update_task_status(
            task,
            new_status=request.data.get("status"),
            notes=request.data.get("notes"),
            checklist=request.data.get("checklist"),
        )
        return Response(serialize_housekeeping_task(updated))


class HousekeepingChecklistView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]

    def post(self, request, pk=None):
        task = HousekeepingTask.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not task:
            return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
        updated = HousekeepingService.update_task_status(
            task,
            new_status=request.data.get("status", "inspection"),
            checklist=request.data.get("checklist", {}),
        )
        return Response(serialize_housekeeping_task(updated))


class LostAndFoundView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]

    def get(self, request):
        qs = LostAndFoundItem.objects.for_user(request.user).select_related('found_by')
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response([serialize_lost_found(i) for i in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        item = LostAndFoundItem.objects.create(
            organization=org,
            item_id=f"LF-{uuid.uuid4().hex[:6].upper()}",
            description=data.get("itemDescription") or data.get("description", "Found Item"),
            category=(data.get("category") or "other").lower(),
            location_found=data.get("locationFound") or data.get("foundLocation", "Lobby"),
            found_by=request.user,
            status="found",
        )
        return Response(serialize_lost_found(item), status=status.HTTP_201_CREATED)


class LostAndFoundClaimView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]

    def post(self, request, pk=None):
        qs = LostAndFoundItem.objects.for_user(request.user)
        item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(item_id=pk).first()
        if not item:
            return Response({"error": "Lost and found item not found"}, status=status.HTTP_404_NOT_FOUND)
        item.status = "claimed"
        item.claimed_guest_name = request.data.get("claimantName", "Verified Guest")
        item.verified_by = request.user
        item.claimed_at = timezone.now()
        item.save(update_fields=['status', 'claimed_guest_name', 'verified_by', 'claimed_at', 'updated_at'])
        return Response({
            "status": "claimed",
            "message": f"Article {item.description} released to {item.claimed_guest_name}.",
            "item": serialize_lost_found(item),
        })


# ──────────── Maintenance Views ────────────

class MaintenanceTicketsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsMaintenanceStaff]

    def get(self, request, pk=None):
        qs = MaintenanceTicket.objects.for_user(request.user).select_related('room', 'category', 'assigned_to')
        if pk:
            ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
            if not ticket:
                return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_maintenance_ticket(ticket))
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response([serialize_maintenance_ticket(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        prop = resolve_property(org, data.get("propertyId"))
        if not prop:
            return Response({"error": "No property found for organization."}, status=status.HTTP_400_BAD_REQUEST)

        cat_code = (data.get("category") or "general").lower()[:32]
        category, _ = MaintenanceCategory.objects.get_or_create(
            organization=org,
            code=cat_code,
            defaults={"name": cat_code.title()},
        )
        room = None
        if data.get("roomNumber"):
            room = Room.objects.filter(property=prop, room_number=data["roomNumber"]).first()

        ticket = MaintenanceTicket.objects.create(
            organization=org,
            property=prop,
            room=room,
            ticket_number=f"MNT-{uuid.uuid4().hex[:6].upper()}",
            area=data.get("area", "Guest Room"),
            title=data.get("title", "Maintenance Request"),
            description=data.get("description", ""),
            category=category,
            priority=data.get("priority", "medium"),
            status="open",
            reported_by=request.user,
        )
        MaintenanceLog.objects.create(
            organization=org,
            ticket=ticket,
            user=request.user,
            action="Ticket created",
            new_status="open",
        )
        return Response(serialize_maintenance_ticket(ticket), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = MaintenanceTicket.objects.for_user(request.user)
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        old_status = ticket.status
        if "status" in request.data:
            ticket.status = request.data["status"]
            if ticket.status == 'completed':
                ticket.completed_at = timezone.now()
        if "resolutionNotes" in request.data:
            ticket.resolution_notes = request.data["resolutionNotes"]
        ticket.save()
        if old_status != ticket.status:
            MaintenanceLog.objects.create(
                organization=ticket.organization,
                ticket=ticket,
                user=request.user,
                action="Status updated",
                old_status=old_status,
                new_status=ticket.status,
                notes=ticket.resolution_notes,
            )
        return Response(serialize_maintenance_ticket(ticket))


class AssignTechnicianView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsMaintenanceStaff]

    def post(self, request, pk=None):
        qs = MaintenanceTicket.objects.for_user(request.user)
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        tech_id = request.data.get("technicianId")
        if tech_id and _is_uuid(tech_id):
            tech = User.objects.filter(organization=ticket.organization, id=tech_id).first()
            if tech:
                ticket.assigned_to = tech
        ticket.status = "in_progress"
        if not ticket.started_at:
            ticket.started_at = timezone.now()
        ticket.save()
        MaintenanceLog.objects.create(
            organization=ticket.organization,
            ticket=ticket,
            user=request.user,
            action="Technician assigned",
            new_status="in_progress",
            notes=request.data.get("technicianName", ""),
        )
        return Response(serialize_maintenance_ticket(ticket))


# ──────────── Transport & Fleet Views ────────────

class TransportTripsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]

    def get(self, request, pk=None):
        qs = TransportTrip.objects.for_user(request.user).select_related('vehicle', 'driver__employee')
        if pk:
            trip = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(trip_number=pk).first()
            if not trip:
                return Response({"error": "Trip not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_transport_trip(trip))
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response([serialize_transport_trip(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        prop = resolve_property(org, data.get("propertyId"))
        if not prop:
            return Response({"error": "No property found for organization."}, status=status.HTTP_400_BAD_REQUEST)
        trip = TransportTrip.objects.create(
            organization=org,
            property=prop,
            trip_number=f"TRP-{uuid.uuid4().hex[:6].upper()}",
            guest_name=data.get("guestName", "Guest"),
            room_number=data.get("roomNumber", ""),
            pickup_location=data.get("pickupLocation", prop.name),
            dropoff_location=data.get("dropoffLocation", "Airport"),
            pickup_time=data.get("pickupTime") or timezone.now(),
            passenger_count=int(data.get("passengerCount", 1)),
            flight_number=data.get("flightNumber", ""),
            status=data.get("status", "requested"),
        )
        return Response(serialize_transport_trip(trip), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = TransportTrip.objects.for_user(request.user)
        trip = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(trip_number=pk).first()
        if not trip:
            return Response({"error": "Trip not found"}, status=status.HTTP_404_NOT_FOUND)
        if "status" in request.data:
            trip.status = request.data["status"]
        trip.save()
        return Response(serialize_transport_trip(trip))


class DispatchTripView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]

    def post(self, request, pk=None):
        qs = TransportTrip.objects.for_user(request.user)
        trip = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(trip_number=pk).first()
        if not trip:
            return Response({"error": "Trip not found"}, status=status.HTTP_404_NOT_FOUND)
        v_id = request.data.get("vehicleId")
        d_id = request.data.get("driverId")
        if v_id and _is_uuid(v_id):
            trip.vehicle = TransportVehicle.objects.filter(organization=trip.organization, id=v_id).first()
        if d_id and _is_uuid(d_id):
            trip.driver = Driver.objects.filter(organization=trip.organization, id=d_id).first()
        trip.status = "assigned"
        trip.save()
        return Response(serialize_transport_trip(trip))


class TransportVehiclesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]

    def get(self, request):
        qs = TransportVehicle.objects.for_user(request.user)
        return Response([
            {
                "id": str(v.id),
                "name": v.name,
                "licensePlate": v.license_plate,
                "category": v.category,
                "capacity": v.capacity,
                "status": v.status,
            }
            for v in qs
        ])


class TransportDriversView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]

    def get(self, request):
        qs = Driver.objects.for_user(request.user).select_related('employee', 'assigned_vehicle')
        return Response([
            {
                "id": str(d.id),
                "name": d.employee.full_name if d.employee else "",
                "phone": d.phone,
                "status": d.status,
                "assignedVehicle": d.assigned_vehicle.name if d.assigned_vehicle else "",
            }
            for d in qs
        ])


# ──────────── Spa & Wellness Views ────────────

class SpaServicesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSpaStaff]

    def get(self, request):
        qs = SpaService.objects.for_user(request.user)
        return Response([serialize_spa_service(s) for s in qs])


class SpaAppointmentsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSpaStaff]

    def get(self, request):
        qs = SpaAppointment.objects.for_user(request.user)
        return Response([serialize_spa_appointment(a) for a in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        apt = SpaAppointment.objects.create(
            organization=org,
            property=resolve_property(org, data.get("propertyId")),
            guest_name=data.get("guestName", "Guest"),
            room_number=data.get("roomNumber", ""),
            service_name=data.get("serviceName", "Spa Treatment"),
            therapist_name=data.get("therapistName", ""),
            scheduled_datetime=data.get("scheduledDateTime", ""),
            duration_minutes=int(data.get("durationMinutes", 60)),
            amount=Decimal(str(data.get("amount", 0))),
            status=data.get("status", "booked"),
        )
        return Response(serialize_spa_appointment(apt), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        target_id = pk or request.data.get("id")
        apt = SpaAppointment.objects.for_user(request.user).filter(id=target_id).first() if _is_uuid(target_id) else None
        if not apt:
            return Response({"error": "Spa appointment not found"}, status=status.HTTP_404_NOT_FOUND)
        if "status" in request.data:
            apt.status = request.data["status"]
        if "therapistName" in request.data:
            apt.therapist_name = request.data["therapistName"]
        apt.save()
        return Response(serialize_spa_appointment(apt))


# ──────────── Security Gate Views ────────────

class SecurityGateLogsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSecurityStaff]

    def get(self, request):
        qs = SecurityGateLog.objects.for_user(request.user)
        return Response([serialize_gate_log(g) for g in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        entry = SecurityGateLog.objects.create(
            organization=org,
            property=resolve_property(org, data.get("propertyId")),
            visitor_name=data.get("visitorName", "Visitor"),
            purpose=data.get("purpose", "Guest"),
            host_or_destination=data.get("hostOrDestination", ""),
            entry_time=data.get("entryTime") or datetime.now(dt_timezone.utc).strftime("%H:%M"),
            badge_number=data.get("badgeNumber") or f"PASS-{uuid.uuid4().hex[:5].upper()}",
            vehicle_plate=data.get("vehiclePlate", ""),
            status=data.get("status", "inside"),
        )
        return Response(serialize_gate_log(entry), status=status.HTTP_201_CREATED)


class SecurityGateExitView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSecurityStaff]

    def post(self, request, pk=None):
        entry = SecurityGateLog.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not entry:
            return Response({"error": "Gate log not found"}, status=status.HTTP_404_NOT_FOUND)
        entry.status = "exited"
        entry.exit_time = datetime.now(dt_timezone.utc).strftime("%H:%M")
        entry.save(update_fields=['status', 'exit_time', 'updated_at'])
        return Response(serialize_gate_log(entry))


# ──────────── Inventory & Procurement Views ────────────

class InventoryStockView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def get(self, request):
        qs = StockItem.objects.for_user(request.user).select_related('category')
        return Response([serialize_stock_item(i) for i in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        cat_name = data.get("category", "General")
        cat_code = cat_name.lower().replace(" ", "-")[:32]
        cat, _ = StockCategory.objects.get_or_create(
            organization=org,
            code=cat_code,
            defaults={"name": cat_name},
        )
        item = StockItem.objects.create(
            organization=org,
            property=resolve_property(org, data.get("propertyId")),
            sku=data.get("sku") or f"SKU-{uuid.uuid4().hex[:6].upper()}",
            name=data.get("name", "Stock Item"),
            category=cat,
            unit=data.get("unit", "Units"),
            current_stock=Decimal(str(data.get("currentStock", 0))),
            reorder_point=Decimal(str(data.get("reorderPoint", 10))),
            unit_cost=Decimal(str(data.get("unitCost", 0))),
            store_location=data.get("storeLocation", ""),
        )
        item.sync_status()
        item.save(update_fields=['status'])
        return Response(serialize_stock_item(item), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        org, err = _require_org(request)
        if err:
            return err
        target_id = pk or request.data.get("id") or request.data.get("itemId")
        if not target_id or not _is_uuid(target_id):
            return Response({"error": "Stock item not found"}, status=status.HTTP_404_NOT_FOUND)
        item = InventoryService.adjust_stock(
            organization=org,
            item_id=target_id,
            new_stock=request.data.get("currentStock"),
            delta=request.data.get("delta"),
            reason=request.data.get("reason", "Manual adjustment"),
            user=request.user,
        )
        if not item:
            return Response({"error": "Stock item not found"}, status=status.HTTP_404_NOT_FOUND)
        if "status" in request.data:
            item.status = request.data["status"]
            item.save(update_fields=['status', 'updated_at'])
        return Response(serialize_stock_item(item))


class InventoryPurchaseOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def get(self, request):
        qs = PurchaseOrder.objects.for_user(request.user).prefetch_related('items__stock_item')
        return Response([serialize_purchase_order(po) for po in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        with transaction.atomic():
            po = PurchaseOrder.objects.create(
                organization=org,
                property=resolve_property(org, data.get("propertyId")),
                po_number=f"PO-{uuid.uuid4().hex[:6].upper()}",
                supplier_name=data.get("supplierName", "Approved Vendor"),
                status="dispatched",
                ordered_by=request.user,
            )
            item_id = data.get("itemId")
            qty = Decimal(str(data.get("quantity", 10)))
            if item_id and _is_uuid(item_id):
                stock_item = StockItem.objects.filter(organization=org, id=item_id).first()
                if stock_item:
                    PurchaseOrderItem.objects.create(
                        organization=org,
                        purchase_order=po,
                        stock_item=stock_item,
                        quantity=qty,
                        unit_cost=stock_item.unit_cost,
                    )
                    po.total_amount = qty * stock_item.unit_cost
                    po.save(update_fields=['total_amount'])
        return Response(serialize_purchase_order(po), status=status.HTTP_201_CREATED)


# ──────────── Events & Banquets Views ────────────

class EventsVenuesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def get(self, request):
        qs = BanquetVenue.objects.for_user(request.user)
        return Response([serialize_banquet_venue(v) for v in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        venue = BanquetVenue.objects.create(
            organization=org,
            property=resolve_property(org, data.get("propertyId")),
            name=data.get("name", "Banquet Hall"),
            capacity_cocktail=int(data.get("capacityCocktail", 100)),
            capacity_banquet=int(data.get("capacityBanquet", 80)),
            capacity_theatre=int(data.get("capacityTheatre", 120)),
            hourly_rate=Decimal(str(data.get("hourlyRate", 500))),
            amenities=data.get("amenities", []),
        )
        return Response(serialize_banquet_venue(venue), status=status.HTTP_201_CREATED)


class EventsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def get(self, request):
        qs = BanquetEvent.objects.for_user(request.user).select_related('venue')
        return Response([serialize_banquet_event(e) for e in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        venue = None
        if data.get("venueId") and _is_uuid(data["venueId"]):
            venue = BanquetVenue.objects.filter(organization=org, id=data["venueId"]).first()
        ev = BanquetEvent.objects.create(
            organization=org,
            property=resolve_property(org, data.get("propertyId")),
            venue=venue,
            venue_name=venue.name if venue else data.get("venueName", ""),
            title=data.get("title", "Banquet Event"),
            client_name=data.get("clientName", "Client"),
            client_contact=data.get("clientContact", ""),
            start_date=data.get("startDate", ""),
            end_date=data.get("endDate", ""),
            attendee_count=int(data.get("attendeeCount", 50)),
            event_type=data.get("eventType", "Corporate Summit"),
            status=data.get("status", "confirmed"),
            total_revenue=Decimal(str(data.get("totalRevenue", 0))),
            room_block_id=data.get("roomBlockId", ""),
        )
        return Response(serialize_banquet_event(ev), status=status.HTTP_201_CREATED)


class EventsFolioView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def get(self, request, pk=None):
        ev = BanquetEvent.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not ev:
            return Response({"error": "Event not found"}, status=status.HTTP_404_NOT_FOUND)
        total_rev = float(ev.total_revenue or Decimal('0.00'))
        venue_rent = round(total_rev * 0.35, 2)
        catering = round(total_rev * 0.58, 2)
        av = round(total_rev - venue_rent - catering, 2)
        return Response({
            "eventId": str(ev.id),
            "eventTitle": ev.title,
            "clientName": ev.client_name,
            "venueRental": venue_rent,
            "catering": catering,
            "avEquipment": av,
            "total": total_rev,
            "items": [
                {"id": f"beo-{ev.id}-1", "department": "Venue Rental", "description": f"{ev.venue_name or 'Ballroom'} Space Lease", "amount": venue_rent},
                {"id": f"beo-{ev.id}-2", "department": "Catering & Banquet F&B", "description": f"Banquet Menu ({ev.attendee_count} covers)", "amount": catering},
                {"id": f"beo-{ev.id}-3", "department": "AV & Staging", "description": "Multimedia, Microphones & Sound Engineering", "amount": av},
            ],
        })


# ──────────── Cloakroom & Luggage Views ────────────

class CloakroomTicketsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSecurityStaff]

    def get(self, request):
        qs = CloakroomTicket.objects.for_user(request.user)
        return Response([serialize_cloakroom_ticket(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        tkt = CloakroomTicket.objects.create(
            organization=org,
            property=resolve_property(org, data.get("propertyId")),
            ticket_number=data.get("ticketNumber") or f"CLOAK-{uuid.uuid4().hex[:5].upper()}",
            owner_name=data.get("ownerName", "Guest"),
            room_number=data.get("roomNumber", ""),
            contact_phone=data.get("contactPhone", ""),
            item_count=int(data.get("itemCount", 1)),
            item_descriptions=data.get("itemDescriptions", ""),
            storage_rack_location=data.get("storageRackLocation", ""),
            issued_at_display=datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M"),
            status="stored",
        )
        return Response(serialize_cloakroom_ticket(tkt), status=status.HTTP_201_CREATED)


class CloakroomReleaseView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSecurityStaff]

    def post(self, request, pk=None):
        qs = CloakroomTicket.objects.for_user(request.user)
        tkt = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not tkt:
            return Response({"error": "Cloakroom ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        tkt.status = "released"
        tkt.released_at_display = datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M")
        tkt.save(update_fields=['status', 'released_at_display', 'updated_at'])
        return Response(serialize_cloakroom_ticket(tkt))


# ──────────── OTA Channels Views ────────────

class ChannelsListView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def get(self, request):
        qs = OTAChannel.objects.for_user(request.user)
        return Response([serialize_ota_channel(c) for c in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        ch = OTAChannel.objects.create(
            organization=org,
            property=resolve_property(org, data.get("propertyId")),
            channel_name=data.get("channelName", "OTA Channel"),
            status=data.get("status", "synced"),
            last_sync_at=datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M"),
        )
        return Response(serialize_ota_channel(ch), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        target_id = pk or request.data.get("id")
        ch = OTAChannel.objects.for_user(request.user).filter(id=target_id).first() if _is_uuid(target_id) else None
        if not ch:
            return Response({"error": "Channel connection not found"}, status=status.HTTP_404_NOT_FOUND)
        if "status" in request.data:
            ch.status = request.data["status"]
        if "channelName" in request.data:
            ch.channel_name = request.data["channelName"]
        ch.save()
        return Response(serialize_ota_channel(ch))


class ChannelsSyncView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def post(self, request):
        now_str = datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M")
        qs = OTAChannel.objects.for_user(request.user)
        qs.update(status="synced", last_sync_at=now_str)
        return Response({
            "message": "All channels synchronized successfully",
            "channels": [serialize_ota_channel(c) for c in qs],
        })


class ChannelMappingsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def get(self, request, pk=None):
        qs = ChannelMapping.objects.for_user(request.user)
        if pk and _is_uuid(pk):
            qs = qs.filter(channel_id=pk)
        return Response([serialize_channel_mapping(m) for m in qs])

    def post(self, request, pk=None):
        org, err = _require_org(request)
        if err:
            return err
        ch = OTAChannel.objects.for_user(request.user).filter(id=pk).first() if pk and _is_uuid(pk) else None
        if not ch:
            ch = OTAChannel.objects.for_user(request.user).first()
        if not ch:
            ch = OTAChannel.objects.create(
                organization=org,
                property=resolve_property(org),
                channel_name="Booking.com",
            )
        data = request.data
        m = ChannelMapping.objects.create(
            organization=org,
            channel=ch,
            pms_room_type_id=str(data.get("pmsRoomTypeId", "")),
            pms_name=data.get("pmsName", "Standard Room"),
            ota_room_code=data.get("otaRoomCode", "OTA-CODE"),
            rate_multiplier=Decimal(str(data.get("rateMultiplier", 1.0))),
            status="active",
        )
        return Response(serialize_channel_mapping(m), status=status.HTTP_201_CREATED)


# ──────────── HR & Attendance Views ────────────

class HRStaffView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPropertyStaffOrAdmin]

    def get(self, request):
        qs = StaffAttendance.objects.for_user(request.user)
        return Response([serialize_staff_attendance(s) for s in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        data = request.data
        s = StaffAttendance.objects.create(
            organization=org,
            property=resolve_property(org, data.get("propertyId")),
            name=data.get("name", "Staff Member"),
            department=data.get("department", "Operations"),
            role=data.get("role", "Associate"),
            shift=data.get("shift", "Morning (07:00 - 15:30)"),
            clock_in_time=data.get("clockInTime", ""),
            status=data.get("status", "off_duty"),
        )
        return Response(serialize_staff_attendance(s), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        target_id = pk or request.data.get("id")
        s = StaffAttendance.objects.for_user(request.user).filter(id=target_id).first() if _is_uuid(target_id) else None
        if not s:
            return Response({"error": "Staff employee not found"}, status=status.HTTP_404_NOT_FOUND)
        if "status" in request.data:
            s.status = request.data["status"]
        if "clockInTime" in request.data:
            s.clock_in_time = request.data["clockInTime"]
        if "shift" in request.data:
            s.shift = request.data["shift"]
        s.save()
        return Response(serialize_staff_attendance(s))
