import pytest
from decimal import Decimal
from rest_framework.test import APIClient
from rest_framework import status

from apps.organizations.models import Organization
from apps.accounts.models import User
from apps.properties.models import Property
from apps.rooms.models import Room, RoomType
from apps.guests.models import GuestProfile
from apps.reservations.models import Reservation
from apps.billing.models import Folio
from apps.billing.services import ChargeEventService
from apps.payments.services import PaymentService
from apps.operations.models import (
    KOTTicket, OperationalEvent, StockItem, StockMovement, PurchaseOrder,
)


@pytest.mark.django_db
class TestPersistentOperationsAndPartialRefund:
    def setup_method(self):
        self.org_a = Organization.objects.create(
            name="Org Alpha", code="org-alpha", contact_email="a@alpha.com"
        )
        self.org_b = Organization.objects.create(
            name="Org Beta", code="org-beta", contact_email="b@beta.com"
        )
        self.user_a = User.objects.create_user(
            email="staff@alpha.com", username="staff_a", password="Password123!",
            organization=self.org_a, role="ORG_ADMIN"
        )
        self.user_b = User.objects.create_user(
            email="staff@beta.com", username="staff_b", password="Password123!",
            organization=self.org_b, role="ORG_ADMIN"
        )
        self.prop_a = Property.objects.create(
            organization=self.org_a, name="Alpha Hotel", code="ALP-1", city="NYC"
        )
        self.rt_a = RoomType.objects.create(
            property=self.prop_a, name="King", code="KING", base_price=Decimal("200.00")
        )
        self.room_a = Room.objects.create(
            property=self.prop_a, room_type=self.rt_a, room_number="101", status="DIRTY"
        )
        self.client_a = APIClient()
        self.client_a.force_authenticate(user=self.user_a)
        self.client_b = APIClient()
        self.client_b.force_authenticate(user=self.user_b)

    def test_operations_require_authentication(self):
        anon = APIClient()
        for url in [
            '/api/v1/dining/tables/',
            '/api/v1/kot/orders/',
            '/api/v1/housekeeping/tasks/',
            '/api/v1/maintenance/tickets/',
            '/api/v1/inventory/stock/',
            '/api/v1/hr/staff/',
        ]:
            res = anon.get(url)
            assert res.status_code == status.HTTP_401_UNAUTHORIZED

    def test_kot_persistence_event_replay_and_tenant_isolation(self):
        res_create = self.client_a.post('/api/v1/dining/orders/kot/', {
            "tableNumber": "T-10",
            "station": "grill",
            "items": [{"name": "Prime Steak", "quantity": 2, "price": 50.00}],
        }, format='json')
        assert res_create.status_code == status.HTTP_201_CREATED
        kot_id = res_create.data['id']
        assert KOTTicket.objects.filter(id=kot_id, organization=self.org_a).exists()
        assert OperationalEvent.objects.filter(organization=self.org_a, entity_id=kot_id).exists()

        # Tenant B cannot see or mutate Tenant A's KOT
        res_b_list = self.client_b.get('/api/v1/kot/orders/')
        assert res_b_list.status_code == status.HTTP_200_OK
        assert len(res_b_list.data) == 0

        res_b_patch = self.client_b.patch(f'/api/v1/kot/orders/{kot_id}/status/', {"status": "ready"}, format='json')
        assert res_b_patch.status_code == status.HTTP_404_NOT_FOUND

        # Replay endpoint returns durable event for Org A
        res_events = self.client_a.get('/api/v1/kot/events/?since=0')
        assert res_events.status_code == status.HTTP_200_OK
        assert len(res_events.data) >= 1
        assert res_events.data[0]['event'] == 'KOT_ORDER_FIRED'

    def test_housekeeping_updates_authoritative_room_status(self):
        res_task = self.client_a.post('/api/v1/housekeeping/tasks/', {
            "roomId": str(self.room_a.id),
            "taskType": "turnover",
            "priority": "high",
        }, format='json')
        assert res_task.status_code == status.HTTP_201_CREATED
        task_id = res_task.data['id']

        res_ready = self.client_a.patch(f'/api/v1/housekeeping/tasks/{task_id}/', {
            "status": "inspected_passed",
        }, format='json')
        assert res_ready.status_code == status.HTTP_200_OK
        self.room_a.refresh_from_db()
        assert self.room_a.status == 'AVAILABLE'

    def test_inventory_stock_movement_and_purchase_order(self):
        res_item = self.client_a.post('/api/v1/inventory/stock/', {
            "name": "Espresso Beans",
            "category": "F&B Provisions",
            "currentStock": 20,
            "reorderPoint": 5,
            "unit": "kg",
        }, format='json')
        assert res_item.status_code == status.HTTP_201_CREATED
        item_id = res_item.data['id']

        res_adj = self.client_a.patch(f'/api/v1/inventory/stock/{item_id}/', {
            "currentStock": 4,
            "reason": "Kitchen audit",
        }, format='json')
        assert res_adj.status_code == status.HTTP_200_OK
        assert res_adj.data['status'] == 'low_stock'
        assert StockMovement.objects.filter(stock_item_id=item_id, movement_type='ADJUSTMENT').exists()

        res_po = self.client_a.post('/api/v1/inventory/po/', {
            "itemId": item_id,
            "quantity": 15,
            "supplierName": "Roasters Co",
        }, format='json')
        assert res_po.status_code == status.HTTP_201_CREATED
        assert PurchaseOrder.objects.filter(organization=self.org_a).exists()

    def test_partial_refund_recalculates_folio_balance_accurately(self):
        guest = GuestProfile.objects.create(
            organization=self.org_a, first_name="Jane", last_name="Doe", email="jane@alpha.com"
        )
        reservation = Reservation.objects.create(
            organization=self.org_a,
            property=self.prop_a,
            confirmation_code="CONF-REFUND-1",
            guest=guest,
            status="IN_HOUSE",
            check_in_date="2026-10-01",
            check_out_date="2026-10-03",
            total_amount=Decimal("200.00"),
        )
        folio = Folio.objects.create(
            organization=self.org_a,
            property=self.prop_a,
            reservation=reservation,
            guest=guest,
            folio_number="FOL-REFUND-1",
            status="OPEN",
        )
        ChargeEventService.post_charge_event(
            folio=folio, source="ROOM_RATE", description="Room stay", amount=Decimal("200.00")
        )
        payment = PaymentService.record_payment(
            folio=folio, amount=Decimal("200.00"), payment_method="CREDIT_CARD"
        )
        folio.refresh_from_db()
        assert folio.balance == Decimal("0.00")

        # Partial refund of $50 should leave $150 paid and $50 balance due
        PaymentService.process_refund(payment=payment, amount=Decimal("50.00"), reason="Late check-in discount")
        folio.refresh_from_db()
        assert folio.total_payments == Decimal("150.00")
        assert folio.balance == Decimal("50.00")
        assert folio.status == "OPEN"
