"""
Comprehensive Restaurant POS (Dining) & Kitchen (KOT/KDS) Integration Tests (Segment 10A):
- Dining tables, menu items, multi-station dining orders, and status state machines
- Kitchen stations, KDS board summary, KOT & item status rollups, and KOT cancellation
- Consistency across DiningOrder <-> KOTTicket <-> Guest Folio ChargeEvents
- Direct POS billing & Room Folio posting with duplicate billing prevention
- Strict Property isolation, Dining vs Kitchen RBAC boundaries, & WebSocket channel auth
"""
import asyncio
import pytest
from datetime import date, timedelta
from decimal import Decimal
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import ChargeEvent, Folio
from apps.billing.services import FolioService
from apps.guests.models import GuestProfile
from apps.operations.consumers import HMOSGatewayConsumer
from apps.operations.models import (
    DiningOrder,
    DiningTable,
    KOTTicket,
    MenuItem,
    OperationalEvent,
)
from apps.organizations.models import Organization
from apps.properties.models import Property
from apps.reservations.services import ReservationService
from apps.rooms.models import Room, RoomType


@pytest.mark.django_db
class TestDiningAndKitchenArchitecture:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Savoy Culinary Group",
            code="SAVOY",
            contact_email="ops@savoy.example",
        )
        self.prop_a = Property.objects.create(
            organization=self.org,
            name="Savoy Palace",
            code="SAV-A",
            address="10 Regent St",
            city="London",
            country="UK",
            contact_email="a@savoy.example",
            contact_phone="+442079460001",
        )
        self.prop_b = Property.objects.create(
            organization=self.org,
            name="Savoy Annex",
            code="SAV-B",
            address="20 Strand",
            city="London",
            country="UK",
            contact_email="b@savoy.example",
            contact_phone="+442079460002",
        )

        # Property A staff
        self.pos_a = User.objects.create_user(
            email="pos.a@savoy.example",
            username="savoy_pos_a",
            password="Password123!",
            organization=self.org,
            role="RESTAURANT_POS",
        )
        self.pos_a.assigned_properties.add(self.prop_a)

        self.chef_a = User.objects.create_user(
            email="chef.a@savoy.example",
            username="savoy_chef_a",
            password="Password123!",
            organization=self.org,
            role="CHEF_KITCHEN",
        )
        self.chef_a.assigned_properties.add(self.prop_a)

        # Property B staff (isolated from Property A)
        self.pos_b = User.objects.create_user(
            email="pos.b@savoy.example",
            username="savoy_pos_b",
            password="Password123!",
            organization=self.org,
            role="RESTAURANT_POS",
        )
        self.pos_b.assigned_properties.add(self.prop_b)

        self.hr_user = User.objects.create_user(
            email="hr@savoy.example",
            username="savoy_hr",
            password="Password123!",
            organization=self.org,
            role="HR",
        )

        self.org_admin = User.objects.create_user(
            email="admin@savoy.example",
            username="savoy_admin",
            password="Password123!",
            organization=self.org,
            role="ORG_ADMIN",
        )

        # Room + Folio in Property A & Property B
        self.rt_a = RoomType.objects.create(
            property=self.prop_a, name="Deluxe", code="DLX-A", base_price=Decimal("300.00")
        )
        self.room_a = Room.objects.create(property=self.prop_a, room_type=self.rt_a, room_number="505")
        self.rt_b = RoomType.objects.create(
            property=self.prop_b, name="Standard", code="STD-B", base_price=Decimal("200.00")
        )
        self.room_b = Room.objects.create(property=self.prop_b, room_type=self.rt_b, room_number="202")

        self.guest = GuestProfile.objects.create(
            organization=self.org,
            first_name="Arthur",
            last_name="Pendelton",
            email="arthur@guest.example",
        )
        res_a = ReservationService.create_reservation(
            organization=self.org,
            property_obj=self.prop_a,
            guest=self.guest,
            room_type_id=self.rt_a.id,
            check_in_date=date.today(),
            check_out_date=date.today() + timedelta(days=2),
            allocated_room=self.room_a,
            idempotency_key="seg10a-res-a",
        )
        self.folio_a = FolioService.get_or_create_folio(res_a)
        ChargeEvent.objects.filter(folio=self.folio_a).delete()
        self.folio_a.recalculate_balance()

        res_b = ReservationService.create_reservation(
            organization=self.org,
            property_obj=self.prop_b,
            guest=self.guest,
            room_type_id=self.rt_b.id,
            check_in_date=date.today(),
            check_out_date=date.today() + timedelta(days=2),
            allocated_room=self.room_b,
            idempotency_key="seg10a-res-b",
        )
        self.folio_b = FolioService.get_or_create_folio(res_b)
        ChargeEvent.objects.filter(folio=self.folio_b).delete()
        self.folio_b.recalculate_balance()

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_dining_order_multistation_kot_rollup_and_direct_billing(self):
        c_pos = self._client(self.pos_a)
        c_chef = self._client(self.chef_a)

        # Create Table + 2 Menu Items on different stations in Property A
        t_res = c_pos.post("/api/v1/dining/tables/", {
            "propertyId": str(self.prop_a.id),
            "tableNumber": "T-A1",
            "section": "Terrace Dining",
            "capacity": 4,
        }, format="json")
        assert t_res.status_code == status.HTTP_201_CREATED
        table_id = t_res.data["id"]

        m_steak = c_pos.post("/api/v1/dining/menu-items/", {
            "propertyId": str(self.prop_a.id),
            "name": "Wagyu Ribeye",
            "category": "Mains",
            "price": "40.00",
            "station": "grill",
        }, format="json")
        m_drink = c_pos.post("/api/v1/dining/menu-items/", {
            "propertyId": str(self.prop_a.id),
            "name": "Smoked Negroni",
            "category": "Cocktails",
            "price": "15.00",
            "station": "bar",
        }, format="json")
        assert m_steak.status_code == status.HTTP_201_CREATED
        assert m_drink.status_code == status.HTTP_201_CREATED

        # Place DiningOrder -> automatically splits into 2 station KOTTickets (grill & bar)
        ord_res = c_pos.post("/api/v1/dining/orders/", {
            "propertyId": str(self.prop_a.id),
            "tableId": table_id,
            "guestCount": 2,
            "guestName": "Walk-in VIP",
            "items": [
                {"menuItemId": m_steak.data["id"], "quantity": 1},
                {"menuItemId": m_drink.data["id"], "quantity": 1},
            ],
        }, format="json")
        assert ord_res.status_code == status.HTTP_201_CREATED
        order_id = ord_res.data["id"]
        assert ord_res.data["subtotal"] == 55.0
        assert ord_res.data["status"] == "sent"
        assert len(ord_res.data["kotTicketIds"]) == 2

        # Kitchen KDS summary & stations show both active tickets
        kds_res = c_chef.get("/api/v1/kot/kds/")
        assert kds_res.status_code == status.HTTP_200_OK
        assert kds_res.data["counts"].get("preparing", 0) == 2
        st_res = c_chef.get("/api/v1/kot/stations/")
        assert st_res.status_code == status.HTTP_200_OK
        assert {s["code"] for s in st_res.data} >= {"grill", "bar"}

        # Chef marks each KOTItem ready -> rolls up each KOTTicket -> syncs DiningOrder to 'ready'
        for kot_id in ord_res.data["kotTicketIds"]:
            ticket = KOTTicket.objects.get(id=kot_id)
            kot_item_id = str(ticket.items.first().id)
            item_res = c_chef.patch(f"/api/v1/kot/orders/{kot_id}/items/{kot_item_id}/status/", {
                "status": "ready",
            }, format="json")
            assert item_res.status_code == status.HTTP_200_OK
            assert item_res.data["ticket"]["status"] == "ready"

            # Illegal backward KOT transition ('ready' -> 'new') blocked cleanly
            bad_kot = c_chef.patch(f"/api/v1/kot/orders/{kot_id}/status/", {
                "status": "new",
            }, format="json")
            assert bad_kot.status_code == status.HTTP_400_BAD_REQUEST

        order_obj = DiningOrder.objects.get(id=order_id)
        assert order_obj.status == "ready"

        # Advance DiningOrder -> served -> billing -> direct POS bill payment
        assert c_pos.patch(f"/api/v1/dining/orders/{order_id}/status/", {"status": "served"}, format="json").status_code == status.HTTP_200_OK
        assert c_pos.patch(f"/api/v1/dining/orders/{order_id}/status/", {"status": "billing"}, format="json").status_code == status.HTTP_200_OK

        bill_res = c_pos.post(f"/api/v1/dining/orders/{order_id}/bill/", {
            "paymentMethod": "CREDIT_CARD",
            "taxAmount": "5.50",
        }, format="json")
        assert bill_res.status_code == status.HTTP_200_OK
        assert bill_res.data["order"]["status"] == "paid"
        assert bill_res.data["order"]["totalAmount"] == 60.50

        # Table automatically released back to 'available'
        assert DiningTable.objects.get(id=table_id).status == "available"

        # Duplicate direct bill OR subsequent folio post on already-paid order is blocked
        dup_bill = c_pos.post(f"/api/v1/dining/orders/{order_id}/bill/", {"paymentMethod": "CASH"}, format="json")
        assert dup_bill.status_code == status.HTTP_400_BAD_REQUEST
        dup_folio = c_pos.post(f"/api/v1/dining/orders/{order_id}/post-to-room/", {
            "roomNumber": "505",
        }, format="json")
        assert dup_folio.status_code == status.HTTP_400_BAD_REQUEST

        # Invalid status transition from terminal 'paid' rejected
        bad_order = c_pos.patch(f"/api/v1/dining/orders/{order_id}/status/", {"status": "sent"}, format="json")
        assert bad_order.status_code == status.HTTP_400_BAD_REQUEST

    def test_kot_cancel_recalculates_order_and_folio_posting_prevents_duplicates(self):
        c_pos = self._client(self.pos_a)
        c_chef = self._client(self.chef_a)

        ord_res = c_pos.post("/api/v1/dining/orders/", {
            "propertyId": str(self.prop_a.id),
            "tableNumber": "T-A2",
            "roomNumber": "505",
            "items": [
                {"name": "Lobster Pasta", "price": "30.00", "quantity": 1, "station": "grill"},
                {"name": "Truffle Tart", "price": "20.00", "quantity": 1, "station": "pastry"},
            ],
        }, format="json")
        assert ord_res.status_code == status.HTTP_201_CREATED
        order_id = ord_res.data["id"]

        # Cancel pastry KOT -> order total must recalculate from 50.00 -> 30.00
        pastry_kot = KOTTicket.objects.get(order_id=order_id, station__code="pastry")
        cancel_res = c_chef.post(f"/api/v1/kot/orders/{pastry_kot.id}/cancel/", {
            "reason": "Out of truffle",
        }, format="json")
        assert cancel_res.status_code == status.HTTP_200_OK
        assert cancel_res.data["cancelledOrder"]["status"] == "cancelled"

        order_obj = DiningOrder.objects.get(id=order_id)
        assert order_obj.total_amount == Decimal("30.00")

        # Post DiningOrder to Room 505 folio using exact order amount
        post_res = c_pos.post(f"/api/v1/dining/orders/{order_id}/post-to-room/", {
            "roomNumber": "505",
            "tip": "3.00",
            "idempotencyKey": "folio-post-a2",
        }, format="json")
        assert post_res.status_code == status.HTTP_200_OK
        assert post_res.data["folioId"] == str(self.folio_a.id)
        assert post_res.data["totalCharged"] == 33.00

        self.folio_a.refresh_from_db()
        assert self.folio_a.total_charges == Decimal("33.00")
        assert ChargeEvent.objects.filter(folio=self.folio_a, status="POSTED").count() == 1

        # Replaying with SAME idempotencyKey returns idempotent success with ZERO extra charge
        replay_res = c_pos.post(f"/api/v1/dining/orders/{order_id}/post-to-room/", {
            "roomNumber": "505",
            "tip": "3.00",
            "idempotencyKey": "folio-post-a2",
        }, format="json")
        assert replay_res.status_code == status.HTTP_200_OK
        assert replay_res.data.get("idempotent") is True
        assert ChargeEvent.objects.filter(folio=self.folio_a, status="POSTED").count() == 1

        # Calling again with DIFFERENT / missing key is blocked to prevent duplicate billing
        dup_res = c_pos.post(f"/api/v1/dining/orders/{order_id}/post-to-room/", {
            "roomNumber": "505",
            "idempotencyKey": "folio-post-a2-second-attempt",
        }, format="json")
        assert dup_res.status_code == status.HTTP_400_BAD_REQUEST
        assert ChargeEvent.objects.filter(folio=self.folio_a, status="POSTED").count() == 1

    def test_property_isolation_rbac_boundaries_and_websocket_channels(self):
        c_pos_a = self._client(self.pos_a)
        c_pos_b = self._client(self.pos_b)
        c_chef_a = self._client(self.chef_a)
        c_hr = self._client(self.hr_user)

        # Create Property A dining resources
        t_res = c_pos_a.post("/api/v1/dining/tables/", {
            "propertyId": str(self.prop_a.id),
            "tableNumber": "T-A9",
        }, format="json")
        assert t_res.status_code == status.HTTP_201_CREATED

        ord_res = c_pos_a.post("/api/v1/dining/orders/", {
            "propertyId": str(self.prop_a.id),
            "tableId": t_res.data["id"],
            "items": [{"name": "Club Sandwich", "price": "18.00", "quantity": 1, "station": "pantry"}],
        }, format="json")
        assert ord_res.status_code == status.HTTP_201_CREATED
        order_a_id = ord_res.data["id"]
        kot_a_id = ord_res.data["kotTicketIds"][0]

        # Property B staff CANNOT list or mutate Property A tables, orders, KOTs, or events
        assert len(c_pos_b.get("/api/v1/dining/tables/").data) == 0
        assert c_pos_b.get(f"/api/v1/dining/orders/{order_a_id}/").status_code == status.HTTP_404_NOT_FOUND
        assert c_pos_b.patch(f"/api/v1/kot/orders/{kot_a_id}/status/", {"status": "ready"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert c_pos_b.post("/api/v1/dining/tables/", {
            "propertyId": str(self.prop_a.id),
            "tableNumber": "T-HIJACK",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        # Property-A-scoped user cannot resolve Property B's folio at all (404),
        # and multi-property ORG_ADMIN cannot cross-post Property A order to Property B folio (403)
        cross_prop_scoped = c_pos_a.post(f"/api/v1/dining/orders/{order_a_id}/post-to-room/", {
            "folioId": str(self.folio_b.id),
        }, format="json")
        assert cross_prop_scoped.status_code == status.HTTP_404_NOT_FOUND

        c_admin = self._client(self.org_admin)
        cross_prop_admin = c_admin.post(f"/api/v1/dining/orders/{order_a_id}/post-to-room/", {
            "folioId": str(self.folio_b.id),
        }, format="json")
        assert cross_prop_admin.status_code == status.HTTP_403_FORBIDDEN

        # CHEF_KITCHEN can read dining menu/tables and write KOTs, but CANNOT modify dining tables or post folio bills
        assert c_chef_a.get("/api/v1/dining/tables/").status_code == status.HTTP_200_OK
        assert c_chef_a.post("/api/v1/dining/tables/", {"tableNumber": "T-CHEF"}, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert c_chef_a.post("/api/v1/dining/orders/folio/", {"roomNumber": "505", "amount": 20}, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert c_chef_a.patch(f"/api/v1/kot/orders/{kot_a_id}/status/", {"status": "ready"}, format="json").status_code == status.HTTP_200_OK

        # HR denied both dining & kot
        assert c_hr.get("/api/v1/dining/orders/").status_code == status.HTTP_403_FORBIDDEN
        assert c_hr.get("/api/v1/kot/orders/").status_code == status.HTTP_403_FORBIDDEN

        # OperationalEvent persisted for Property A and replayable
        assert OperationalEvent.objects.filter(
            organization=self.org, property=self.prop_a, entity_id=kot_a_id
        ).exists()
        replay = c_chef_a.get("/api/v1/kot/events/?since=0")
        assert replay.status_code == status.HTTP_200_OK
        assert len(replay.data) >= 1

        # WebSocket channel authorization for dining_{prop_id} and kot_{prop_id}
        async def _check_ws():
            cons = HMOSGatewayConsumer()
            cons.user = self.pos_a
            cons.organization = self.org
            cons.allowed_properties = [str(self.prop_a.id)]
            assert await cons._authorize_subscription(f"dining_{self.prop_a.id}") is True
            assert await cons._authorize_subscription(f"kot_{self.prop_a.id}") is True
            assert await cons._authorize_subscription(f"dining_{self.prop_b.id}") is False
            assert await cons._authorize_subscription(f"kot_{self.prop_b.id}") is False

        asyncio.run(_check_ws())
