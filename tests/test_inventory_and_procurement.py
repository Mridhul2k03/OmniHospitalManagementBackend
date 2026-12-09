"""
Comprehensive Inventory & Procurement Integration & Concurrency Tests (Segment 10D):
- Stock items, low-stock threshold syncing, movements ledger, and negative stock prevention
- Idempotent stock adjustments & controlled departmental consumption (consume action RBAC)
- Multi-item Purchase Orders, status transitions, and atomic Goods Receipt (no double-receipt)
- Strict property-level stock and procurement isolation + WebSocket channel auth
- Multi-threaded concurrent stock deduction integrity test (zero negative stock / overspend)
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import pytest
from django.db import close_old_connections
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.operations.consumers import HMOSGatewayConsumer
from apps.operations.models import (
    OperationalEvent,
    PurchaseOrder,
    StockCategory,
    StockItem,
    StockMovement,
)
from apps.operations.services import InventoryService
from apps.organizations.models import Organization
from apps.properties.models import Property


@pytest.mark.django_db
class TestInventoryAndProcurementArchitecture:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Regency Procurement Corp",
            code="REGPROC",
            contact_email="supply@regproc.example",
        )
        self.prop_a = Property.objects.create(
            organization=self.org, name="Regency North", code="REG-A",
            address="1 North Ave", city="Seattle", country="US",
            contact_email="a@regproc.example", contact_phone="+12065550101",
        )
        self.prop_b = Property.objects.create(
            organization=self.org, name="Regency South", code="REG-B",
            address="2 South Ave", city="Seattle", country="US",
            contact_email="b@regproc.example", contact_phone="+12065550102",
        )

        self.mgr_a = User.objects.create_user(
            email="mgr.a@regproc.example", username="reg_mgr_a", password="Password123!",
            organization=self.org, role="PROPERTY_MANAGER",
        )
        self.mgr_a.assigned_properties.add(self.prop_a)

        self.mgr_b = User.objects.create_user(
            email="mgr.b@regproc.example", username="reg_mgr_b", password="Password123!",
            organization=self.org, role="PROPERTY_MANAGER",
        )
        self.mgr_b.assigned_properties.add(self.prop_b)

        self.chef_a = User.objects.create_user(
            email="chef.a@regproc.example", username="reg_chef_a", password="Password123!",
            organization=self.org, role="CHEF_KITCHEN",
        )
        self.chef_a.assigned_properties.add(self.prop_a)

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_stock_adjustments_idempotency_negative_guard_and_dept_consumption(self):
        c_mgr = self._client(self.mgr_a)
        c_chef = self._client(self.chef_a)

        # Create stock item in Property A
        create_res = c_mgr.post("/api/v1/inventory/stock/", {
            "propertyId": str(self.prop_a.id),
            "sku": "BEEF-WAGYU-01",
            "name": "Wagyu Striploin",
            "category": "F&B Provisions",
            "unit": "kg",
            "currentStock": "20.00",
            "reorderPoint": "10.00",
            "unitCost": "45.00",
        }, format="json")
        assert create_res.status_code == status.HTTP_201_CREATED
        assert create_res.data["status"] == "optimal"
        item_id = create_res.data["id"]

        # Duplicate delta adjustment with identical idempotencyKey applies ONCE
        adj1 = c_mgr.patch(f"/api/v1/inventory/stock/{item_id}/", {
            "delta": "-12.00",
            "reason": "Kitchen prep batch",
            "idempotencyKey": "idem-prep-01",
        }, format="json")
        adj2 = c_mgr.patch(f"/api/v1/inventory/stock/{item_id}/", {
            "delta": "-12.00",
            "reason": "Kitchen prep batch",
            "idempotencyKey": "idem-prep-01",
        }, format="json")
        assert adj1.status_code == status.HTTP_200_OK
        assert adj2.status_code == status.HTTP_200_OK
        assert adj2.data["currentStock"] == 8.0
        assert adj2.data["status"] == "low_stock"
        assert OperationalEvent.objects.filter(
            organization=self.org, property=self.prop_a, channel="inventory", event_type="INVENTORY_LOW_STOCK"
        ).exists()

        # Negative stock prevented cleanly
        assert c_mgr.patch(f"/api/v1/inventory/stock/{item_id}/", {"delta": "-15.00"}, format="json").status_code == status.HTTP_400_BAD_REQUEST
        assert c_mgr.patch(f"/api/v1/inventory/stock/{item_id}/", {"currentStock": "-1.00"}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # CHEF_KITCHEN cannot create/edit stock items directly (403), but CAN call controlled /consume/
        assert c_chef.post("/api/v1/inventory/stock/", {"name": "Blocked"}, format="json").status_code == status.HTTP_403_FORBIDDEN
        consume_res = c_chef.post(f"/api/v1/inventory/stock/{item_id}/consume/", {
            "quantity": "5.00",
            "department": "dining",
            "reference": "KOT-101",
            "reason": "Dinner service",
            "idempotencyKey": "consume-kot-101",
        }, format="json")
        assert consume_res.status_code == status.HTTP_200_OK
        assert consume_res.data["currentStock"] == 3.0
        assert consume_res.data["status"] == "reorder_required"

        # Movements ledger tracks Opening IN + Adjustment OUT + Consume OUT = 3 rows
        mv_res = c_mgr.get(f"/api/v1/inventory/movements/?itemId={item_id}")
        assert mv_res.status_code == status.HTTP_200_OK
        assert len(mv_res.data) == 3

    def test_procurement_po_lifecycle_goods_receipt_and_property_isolation(self):
        c_mgr_a = self._client(self.mgr_a)
        c_mgr_b = self._client(self.mgr_b)

        item1 = c_mgr_a.post("/api/v1/inventory/stock/", {
            "propertyId": str(self.prop_a.id), "name": "Espresso Beans", "currentStock": "5.00", "reorderPoint": "8.00", "unitCost": "12.50",
        }, format="json").data
        item2 = c_mgr_a.post("/api/v1/inventory/stock/", {
            "propertyId": str(self.prop_a.id), "name": "Bath Robes", "currentStock": "2.00", "reorderPoint": "10.00", "unitCost": "20.00",
        }, format="json").data

        # Multi-line draft Purchase Order
        po_res = c_mgr_a.post("/api/v1/inventory/po/", {
            "propertyId": str(self.prop_a.id),
            "supplierName": "Pacific Hospitality Supply",
            "supplierContact": "+12065558888",
            "status": "draft",
            "items": [
                {"itemId": item1["id"], "quantity": "10.00"},
                {"itemId": item2["id"], "quantity": "5.00"},
            ],
        }, format="json")
        assert po_res.status_code == status.HTTP_201_CREATED
        assert po_res.data["totalAmount"] == 225.0
        assert len(po_res.data["items"]) == 2
        po_id = po_res.data["id"]

        # Draft PO cannot be received before dispatch
        assert c_mgr_a.post(f"/api/v1/inventory/po/{po_id}/receive/", {}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Dispatch -> Receive goods -> updates stock atomically & prevents double receipt
        assert c_mgr_a.patch(f"/api/v1/inventory/po/{po_id}/", {"status": "dispatched"}, format="json").status_code == status.HTTP_200_OK
        rcv_res = c_mgr_a.post(f"/api/v1/inventory/po/{po_id}/receive/", {"notes": "Checked at loading dock"}, format="json")
        assert rcv_res.status_code == status.HTTP_200_OK
        assert rcv_res.data["status"] == "received"
        assert rcv_res.data["receivedAt"] is not None

        assert StockItem.objects.get(id=item1["id"]).current_stock == Decimal("15.00")
        assert StockItem.objects.get(id=item2["id"]).current_stock == Decimal("7.00")

        # Double receipt and backward transition rejected
        assert c_mgr_a.post(f"/api/v1/inventory/po/{po_id}/receive/", {}, format="json").status_code == status.HTTP_400_BAD_REQUEST
        assert c_mgr_a.patch(f"/api/v1/inventory/po/{po_id}/", {"status": "dispatched"}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Property B manager isolated from Property A stock, movements, POs, and cross-property PO items
        assert len(c_mgr_b.get("/api/v1/inventory/stock/").data) == 0
        assert len(c_mgr_b.get("/api/v1/inventory/movements/").data) == 0
        assert len(c_mgr_b.get("/api/v1/inventory/po/").data) == 0
        assert c_mgr_b.patch(f"/api/v1/inventory/stock/{item1['id']}/", {"delta": "-1"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert c_mgr_b.post("/api/v1/inventory/po/", {
            "propertyId": str(self.prop_b.id),
            "itemId": item1["id"],
            "quantity": "5.00",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        # WebSocket subscription authorization for inventory_ channel
        async def _check_ws():
            cons = HMOSGatewayConsumer()
            cons.user = self.mgr_a
            cons.organization = self.org
            cons.allowed_properties = [str(self.prop_a.id)]
            assert await cons._authorize_subscription(f"inventory_{self.prop_a.id}") is True
            assert await cons._authorize_subscription(f"inventory_{self.prop_b.id}") is False

        asyncio.run(_check_ws())


@pytest.mark.django_db(transaction=True)
class TestInventoryConcurrencySafety:
    def test_concurrent_stock_consumption_prevents_negative_stock(self):
        org = Organization.objects.create(
            name="Concurrent Pantry Org", code="CONCPAN", contact_email="pantry@conc.example"
        )
        prop = Property.objects.create(
            organization=org, name="Conc Hotel", code="CON-H",
            address="1 Lock Way", city="Austin", country="US",
            contact_email="h@conc.example", contact_phone="+15125550199",
        )
        cat = StockCategory.objects.create(organization=org, property=prop, name="Beverages", code="beverages")
        item = StockItem.objects.create(
            organization=org, property=prop, category=cat,
            sku="CHAMP-01", name="Vintage Champagne",
            current_stock=Decimal("10.00"), reorder_point=Decimal("3.00"), unit_cost=Decimal("90.00"),
        )

        # 4 threads each attempt to consume 4.00 from 10.00 available -> max 2 can succeed (8.00 consumed, 2.00 left)
        import time
        from django.db import OperationalError

        def attempt_consume(idx):
            for _ in range(5):
                close_old_connections()
                try:
                    InventoryService.consume_stock(
                        organization=org,
                        item_id=item.id,
                        quantity=Decimal("4.00"),
                        department="dining",
                        reason=f"Concurrent table #{idx}",
                        idempotency_key=f"conc-consume-{idx}",
                    )
                    return ("ok", idx)
                except OperationalError as exc:
                    if "locked" in str(exc).lower():
                        time.sleep(0.05)
                        continue
                    return ("err", str(exc))
                except Exception as exc:
                    return ("err", str(exc))
                finally:
                    close_old_connections()
            return ("err", "SQLite busy timeout")

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(attempt_consume, range(4)))

        successes = [r for r in results if r[0] == "ok"]
        failures = [r for r in results if r[0] == "err"]
        assert len(successes) == 2
        assert len(failures) == 2
        assert all("Insufficient stock" in msg for _, msg in failures)

        item.refresh_from_db()
        assert item.current_stock == Decimal("2.00")
        assert item.status == "low_stock"
        assert StockMovement.objects.filter(stock_item=item, movement_type="OUT").count() == 2
