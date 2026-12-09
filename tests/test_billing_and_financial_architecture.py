"""
Comprehensive Billing & Financial Architecture Integration Tests (Segment 09):
- Explicit Decimal currency & rounding policies (USD 2dp, JPY 0dp, KWD 3dp, ROUND_HALF_UP)
- Unified Guest Folio across departments (Room, Dining, Spa, Transport) via DepartmentBillingService
- Idempotent charge posting & charge voiding with audit reasons
- Discounts & Adjustments (role-restricted + linked reference events)
- Single, Partial, Split Payments & Partial/Full/Over-Refund protection
- Closed folio immutability & HTTP PUT/PATCH/DELETE immutability on Folios and Payments
- Persisted Invoice generation, Night Audit aggregated Decimal totals, & General Ledger CSV export
"""
import csv
import io
import pytest
from datetime import date, timedelta
from decimal import Decimal
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import ChargeEvent, Folio, Invoice
from apps.billing.services import FolioService
from apps.guests.models import GuestProfile
from apps.organizations.models import Organization
from apps.payments.models import Payment
from apps.properties.models import Property
from apps.reservations.services import ReservationService
from apps.rooms.models import Room, RoomType
from common.finance import currency_quantum, quantize_money


@pytest.mark.django_db
class TestBillingAndFinancialArchitecture:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Meridian Hospitality Group",
            code="MERIDIAN",
            contact_email="finance@meridian.example",
        )
        self.prop = Property.objects.create(
            organization=self.org,
            name="Meridian Grand",
            code="MGD-1",
            address="100 Ledger Blvd",
            city="Chicago",
            state="IL",
            country="US",
            postal_code="60601",
            contact_email="desk@meridian.example",
            contact_phone="+13125550100",
        )
        self.rt = RoomType.objects.create(
            property=self.prop,
            name="Executive King",
            code="EXEC-K",
            base_occupancy=2,
            max_occupancy=2,
            base_price=Decimal("250.00"),
        )
        self.room = Room.objects.create(
            property=self.prop,
            room_type=self.rt,
            room_number="505",
        )
        self.guest = GuestProfile.objects.create(
            organization=self.org,
            first_name="Elena",
            last_name="Vance",
            email="elena.vance@guest.example",
            phone_number="+13125550987",
        )

        self.org_admin = User.objects.create_user(
            email="admin@meridian.example",
            username="meridian_admin",
            password="Password123!",
            organization=self.org,
            role="ORG_ADMIN",
        )
        self.accountant = User.objects.create_user(
            email="acct@meridian.example",
            username="meridian_acct",
            password="Password123!",
            organization=self.org,
            role="ACCOUNTANT",
        )
        self.front_desk = User.objects.create_user(
            email="fd@meridian.example",
            username="meridian_fd",
            password="Password123!",
            organization=self.org,
            role="FRONT_DESK",
        )

        self.reservation = ReservationService.create_reservation(
            organization=self.org,
            property_obj=self.prop,
            guest=self.guest,
            room_type_id=self.rt.id,
            check_in_date=date.today(),
            check_out_date=date.today() + timedelta(days=2),
            total_adults=1,
            allocated_room=self.room,
            idempotency_key="seg09-res-001",
        )
        self.folio = FolioService.get_or_create_folio(self.reservation)
        # Clear any pre-posted folio charges so each test tracks exact delta cleanly
        ChargeEvent.objects.filter(folio=self.folio).delete()
        self.folio.recalculate_balance()

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_currency_rounding_policy_usd_jpy_and_kwd(self):
        assert currency_quantum("USD") == Decimal("0.01")
        assert currency_quantum("JPY") == Decimal("1")
        assert currency_quantum("KWD") == Decimal("0.001")

        # ROUND_HALF_UP policy check
        assert quantize_money("10.005", "USD") == Decimal("10.01")
        assert quantize_money("100.5", "JPY") == Decimal("101")
        assert quantize_money("1.2345", "KWD") == Decimal("1.235")

        # JPY folio quantization through ChargeEvent posting
        self.folio.currency = "JPY"
        self.folio.save(update_fields=["currency"])
        c_acct = self._client(self.accountant)
        resp = c_acct.post(f"/api/v1/folios/{self.folio.id}/charges/", {
            "source": "OTHER",
            "description": "Concierge Service (JPY)",
            "amount": "1500.50",
            "tax_amount": "150.50",
            "idempotency_key": "jpy-chg-1",
        }, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        self.folio.refresh_from_db()
        assert self.folio.total_charges == Decimal("1652.00")

    def test_unified_folio_department_charges_idempotency_and_void(self):
        c_admin = self._client(self.org_admin)

        # 1. Room charge with idempotency_key
        payload = {
            "source": "ROOM_RATE",
            "description": "Night 1 Room Charge",
            "amount": "250.00",
            "tax_amount": "25.00",
            "idempotency_key": "room-night-1",
        }
        r1 = c_admin.post(f"/api/v1/folios/{self.folio.id}/charges/", payload, format="json")
        r2 = c_admin.post(f"/api/v1/folios/{self.folio.id}/charges/", payload, format="json")
        assert r1.status_code == status.HTTP_201_CREATED
        assert r2.status_code == status.HTTP_201_CREATED
        assert r1.data["charge_event"]["id"] == r2.data["charge_event"]["id"]

        # 2. Dining POS folio charge
        res_din = c_admin.post("/api/v1/dining/orders/folio/", {
            "roomNumber": "505",
            "amount": "80.00",
            "tip": "12.00",
            "orderNumber": "DIN-505",
            "idempotencyKey": "din-505-idemp",
        }, format="json")
        assert res_din.status_code == status.HTTP_200_OK
        assert res_din.data["folioId"] == str(self.folio.id)

        # 3. Spa appointment posted to folio
        res_spa = c_admin.post("/api/v1/spa/appointments/", {
            "propertyId": str(self.prop.id),
            "guestName": "Elena Vance",
            "roomNumber": "505",
            "serviceName": "Deep Tissue Massage",
            "scheduledDateTime": "2026-12-10T15:00:00Z",
            "amount": "120.00",
            "postToFolio": True,
            "idempotencyKey": "spa-505-idemp",
        }, format="json")
        assert res_spa.status_code == status.HTTP_201_CREATED
        assert res_spa.data["folioId"] == str(self.folio.id)
        assert res_spa.data["chargeEventId"].startswith("EVT-")

        # 4. Transport trip posted to folio
        res_trp = c_admin.post("/api/v1/transport/trips/", {
            "propertyId": str(self.prop.id),
            "guestName": "Elena Vance",
            "roomNumber": "505",
            "pickupLocation": "ORD Airport",
            "dropoffLocation": "Meridian Grand",
            "amount": "65.00",
            "postToFolio": True,
            "idempotencyKey": "trp-505-idemp",
        }, format="json")
        assert res_trp.status_code == status.HTTP_201_CREATED
        assert res_trp.data["folioId"] == str(self.folio.id)
        assert res_trp.data["chargeEventId"].startswith("EVT-")

        self.folio.refresh_from_db()
        # Total: (250+25) + (80+12) + 120 + 65 = 552.00
        assert self.folio.total_charges == Decimal("552.00")

        # 5. Void the Transport charge cleanly
        trp_evt = ChargeEvent.objects.get(event_id=res_trp.data["chargeEventId"])
        void_res = c_admin.post(f"/api/v1/folios/{self.folio.id}/void-charge/", {
            "charge_id": str(trp_evt.id),
            "void_reason": "Complimentary VIP airport transfer",
        }, format="json")
        assert void_res.status_code == status.HTTP_200_OK
        self.folio.refresh_from_db()
        assert self.folio.total_charges == Decimal("487.00")

    def test_discounts_and_adjustments_role_guard_and_calculation(self):
        c_fd = self._client(self.front_desk)
        c_acct = self._client(self.accountant)

        chg_res = c_acct.post(f"/api/v1/folios/{self.folio.id}/charges/", {
            "source": "ROOM_RATE",
            "description": "Suite Night",
            "amount": "200.00",
            "tax_amount": "20.00",
        }, format="json")
        assert chg_res.status_code == status.HTTP_201_CREATED
        charge_id = chg_res.data["charge_event"]["id"]

        # Front desk cannot issue discounts/adjustments directly
        denied = c_fd.post(f"/api/v1/folios/{self.folio.id}/adjustments/", {
            "type": "DISCOUNT",
            "amount": "25.00",
            "reason": "Unauthorized comp",
        }, format="json")
        assert denied.status_code == status.HTTP_403_FORBIDDEN

        # Accountant issues a $30.00 discount linked to the charge
        disc = c_acct.post(f"/api/v1/folios/{self.folio.id}/adjustments/", {
            "type": "DISCOUNT",
            "amount": "30.00",
            "reason": "Corporate loyalty allowance",
            "reference_event_id": charge_id,
        }, format="json")
        assert disc.status_code == status.HTTP_201_CREATED
        assert Decimal(disc.data["charge_event"]["total_amount"]) == Decimal("-30.00")

        # Accountant posts a +$10.00 fee adjustment
        adj = c_acct.post(f"/api/v1/folios/{self.folio.id}/adjustments/", {
            "type": "ADJUSTMENT",
            "amount": "10.00",
            "reason": "Late checkout surcharge",
        }, format="json")
        assert adj.status_code == status.HTTP_201_CREATED

        self.folio.refresh_from_db()
        # 220.00 - 30.00 + 10.00 = 200.00
        assert self.folio.total_charges == Decimal("200.00")
        assert self.folio.balance == Decimal("200.00")

    def test_split_payments_partial_settlement_and_over_refund_protection(self):
        c_acct = self._client(self.accountant)
        c_acct.post(f"/api/v1/folios/{self.folio.id}/charges/", {
            "source": "ROOM_RATE",
            "description": "Two-night stay",
            "amount": "300.00",
        }, format="json")

        # 1. Atomic split payment: $120 CASH + $80 CREDIT_CARD = $200 partial payment
        split_resp = c_acct.post("/api/v1/payments/split/", {
            "folio_id": str(self.folio.id),
            "tenders": [
                {"amount": "120.00", "payment_method": "CASH", "idempotency_key": "split-cash-1"},
                {"amount": "80.00", "payment_method": "CREDIT_CARD", "idempotency_key": "split-card-1"},
            ],
        }, format="json")
        assert split_resp.status_code == status.HTTP_201_CREATED
        assert len(split_resp.data["payments"]) == 2
        assert split_resp.data["folio_balance"] == 100.0

        card_payment_id = split_resp.data["payments"][1]["id"]

        # 2. Final $100 payment settles folio
        pay2 = c_acct.post(f"/api/v1/folios/{self.folio.id}/payments/", {
            "amount": "100.00",
            "payment_method": "UPI",
            "idempotency_key": "final-upi-1",
        }, format="json")
        assert pay2.status_code == status.HTTP_200_OK
        assert pay2.data["new_balance"] == 0.0
        self.folio.refresh_from_db()
        assert self.folio.status == "SETTLED"

        # 3. Partial refund ($50.00 on $80.00 card payment)
        ref1 = c_acct.post(f"/api/v1/payments/{card_payment_id}/refund/", {
            "amount": "50.00",
            "reason": "Partial service recovery credit",
        }, format="json")
        assert ref1.status_code == status.HTTP_200_OK
        assert ref1.data["payment_status"] == "PARTIALLY_REFUNDED"
        assert ref1.data["folio_balance"] == 50.0

        # 4. Over-refund ($40.00 on remaining $30.00) must fail
        over_ref = c_acct.post(f"/api/v1/payments/{card_payment_id}/refund/", {
            "amount": "40.00",
            "reason": "Excessive refund attempt",
        }, format="json")
        assert over_ref.status_code == status.HTTP_400_BAD_REQUEST

        # 5. Remaining $30.00 refund transitions payment to REFUNDED
        ref2 = c_acct.post(f"/api/v1/payments/{card_payment_id}/refund/", {
            "amount": "30.00",
            "reason": "Remaining card refund",
        }, format="json")
        assert ref2.status_code == status.HTTP_200_OK
        assert ref2.data["payment_status"] == "REFUNDED"
        assert ref2.data["folio_balance"] == 80.0

    def test_financial_immutability_and_closed_folio_guards(self):
        c_acct = self._client(self.accountant)
        c_acct.post(f"/api/v1/folios/{self.folio.id}/charges/", {
            "source": "ROOM_RATE",
            "description": "Night 1",
            "amount": "150.00",
        }, format="json")
        pay_res = c_acct.post("/api/v1/payments/", {
            "folio_id": str(self.folio.id),
            "amount": "150.00",
            "payment_method": "CASH",
        }, format="json")
        assert pay_res.status_code == status.HTTP_201_CREATED
        payment_id = pay_res.data["payment"]["id"]

        # Direct DELETE/PATCH/PUT on Folios & Payments blocked (405 FINANCIAL_IMMUTABLE)
        assert c_acct.delete(f"/api/v1/folios/{self.folio.id}/").status_code == status.HTTP_405_METHOD_NOT_ALLOWED
        assert c_acct.patch(f"/api/v1/folios/{self.folio.id}/", {"status": "OPEN"}, format="json").status_code == status.HTTP_405_METHOD_NOT_ALLOWED
        assert c_acct.delete(f"/api/v1/payments/{payment_id}/").status_code == status.HTTP_405_METHOD_NOT_ALLOWED
        assert c_acct.patch(f"/api/v1/payments/{payment_id}/", {"amount": "1.00"}, format="json").status_code == status.HTTP_405_METHOD_NOT_ALLOWED

        # Close settled folio
        close_res = c_acct.post(f"/api/v1/folios/{self.folio.id}/close/")
        assert close_res.status_code == status.HTTP_200_OK
        self.folio.refresh_from_db()
        assert self.folio.status == "CLOSED"

        # Posting charge or payment to CLOSED folio is rejected
        closed_chg = c_acct.post(f"/api/v1/folios/{self.folio.id}/charges/", {
            "source": "OTHER",
            "description": "Late charge",
            "amount": "20.00",
        }, format="json")
        assert closed_chg.status_code == status.HTTP_400_BAD_REQUEST

        closed_pay = c_acct.post("/api/v1/payments/", {
            "folio_id": str(self.folio.id),
            "amount": "10.00",
            "payment_method": "CASH",
        }, format="json")
        assert closed_pay.status_code == status.HTTP_400_BAD_REQUEST

    def test_invoice_generation_night_audit_and_gl_export(self):
        c_admin = self._client(self.org_admin)

        c_admin.post(f"/api/v1/folios/{self.folio.id}/charges/", {
            "source": "ROOM_RATE",
            "description": "Suite Night",
            "amount": "200.00",
            "tax_amount": "20.00",
        }, format="json")
        c_admin.post("/api/v1/dining/orders/folio/", {
            "roomNumber": "505",
            "amount": "50.00",
            "tip": "5.00",
            "orderNumber": "DIN-901",
        }, format="json")
        c_admin.post(f"/api/v1/folios/{self.folio.id}/adjustments/", {
            "type": "DISCOUNT",
            "amount": "15.00",
            "reason": "VIP Dining Discount",
        }, format="json")
        pay_res = c_admin.post("/api/v1/payments/", {
            "folio_id": str(self.folio.id),
            "amount": "100.00",
            "payment_method": "CREDIT_CARD",
        }, format="json")
        assert pay_res.status_code == status.HTTP_201_CREATED
        pid = pay_res.data["payment"]["id"]

        c_admin.post(f"/api/v1/payments/{pid}/refund/", {
            "amount": "20.00",
            "reason": "Bar adjustment refund",
        }, format="json")

        # 1. Persisted Invoice Generation
        inv_res = c_admin.post(f"/api/v1/folios/{self.folio.id}/generate-invoice/", {}, format="json")
        assert inv_res.status_code == status.HTTP_201_CREATED
        assert Invoice.objects.filter(folio=self.folio).count() == 1
        assert Decimal(inv_res.data["invoice"]["subtotal"]) == Decimal("235.00")
        assert Decimal(inv_res.data["invoice"]["tax"]) == Decimal("25.00")
        assert Decimal(inv_res.data["invoice"]["total"]) == Decimal("260.00")

        # 2. Night Audit
        audit_res = c_admin.post("/api/v1/folios/night-audit/")
        assert audit_res.status_code == status.HTTP_200_OK
        assert audit_res.data["open_folios_count"] == 1
        assert audit_res.data["total_daily_revenue"] == 260.0
        assert audit_res.data["total_payments_reconciled"] == 80.0
        assert audit_res.data["total_outstanding_receivables"] == 180.0

        # 3. GL Export CSV accounts (1010 Cash, 1020 Refunds, 4020 F&B, 4060/4010 Revenue, 2200 Tax, 4090 Discount)
        gl_res = c_admin.get("/api/v1/finance/gl-export/")
        assert gl_res.status_code == status.HTTP_200_OK
        rows = list(csv.reader(io.StringIO(gl_res.content.decode("utf-8"))))
        account_codes = {r[1] for r in rows[1:]}
        assert "1010" in account_codes
        assert "1020" in account_codes
        assert "4020" in account_codes
        assert "2200" in account_codes
        assert "4090" in account_codes
