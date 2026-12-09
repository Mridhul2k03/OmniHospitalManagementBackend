"""
Comprehensive Corporate Governance, Shareholder Portal, Dynamic Pricing, and Loyalty Tests (Segment 12):
- Regions, Property Groups, Executive Assignments, cross-org FK validation, & region-scoped KPIs
- Canonical Occupancy %, ADR, RevPAR, Revenue Mix (POSTED ChargeEvents), Occupancy Trend, Board Pack PDF
- Empty-state responses without fake numbers or fabricated GOPPAR
- Shareholder strict asset scoping (`authorized_properties`), certified-only filings, own dividend vouchers,
  and 403 blocking across unrelated guest, HR, and operational mutation endpoints
- Dynamic pricing real occupancy pace, deterministic rule priority, conflict rejection, clamping, & overrides
- Loyalty member enrollment, review rating 1..5 & responses, promo campaign bounds, and empty states
"""
from datetime import date, timedelta
from decimal import Decimal
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import ChargeEvent, Folio
from apps.corporate.models import (
    DividendDistribution,
    ExecutiveAssignment,
    FinancialReport,
    Region,
    ShareholderProfile,
)
from apps.guests.models import GuestProfile
from apps.organizations.models import Organization
from apps.payments.models import PaymentRefund
from apps.properties.models import Property
from apps.reservations.services import ReservationService
from apps.rooms.models import Room, RoomType


@pytest.mark.django_db
class TestCorporateShareholderPricingLoyalty:
    def setup_method(self):
        self.org_a = Organization.objects.create(
            name="Meridian Hospitality", code="MERIDIAN", contact_email="corp@meridian.example"
        )
        self.org_b = Organization.objects.create(
            name="Other Chain", code="OTHERC", contact_email="corp@other.example"
        )

        self.region_east = Region.objects.create(organization=self.org_a, name="East Coast", code="east")
        self.region_west = Region.objects.create(organization=self.org_a, name="West Coast", code="west")
        self.region_b = Region.objects.create(organization=self.org_b, name="Other Region", code="other-reg")

        self.prop_e = Property.objects.create(
            organization=self.org_a, region=self.region_east,
            name="Meridian Boston", code="MER-BOS",
            address="10 Bay St", city="Boston", state="MA", country="US",
            contact_email="bos@meridian.example", contact_phone="+16175550101",
        )
        self.prop_w = Property.objects.create(
            organization=self.org_a, region=self.region_west,
            name="Meridian Seattle", code="MER-SEA",
            address="20 Pine St", city="Seattle", state="WA", country="US",
            contact_email="sea@meridian.example", contact_phone="+12065550102",
        )
        self.prop_b = Property.objects.create(
            organization=self.org_b, region=self.region_b,
            name="Other Hotel", code="OTH-1",
            address="99 Other Ave", city="Dallas", state="TX", country="US",
            contact_email="oth@other.example", contact_phone="+12145550103",
        )

        self.rt_e = RoomType.objects.create(
            property=self.prop_e, name="Harbor King", code="HBK", base_price=Decimal("200.00")
        )
        self.room_e1 = Room.objects.create(property=self.prop_e, room_type=self.rt_e, room_number="101", status="OCCUPIED")
        self.room_e2 = Room.objects.create(property=self.prop_e, room_type=self.rt_e, room_number="102", status="AVAILABLE")

        self.rt_w = RoomType.objects.create(
            property=self.prop_w, name="Sound Suite", code="SND", base_price=Decimal("300.00")
        )
        self.room_w1 = Room.objects.create(property=self.prop_w, room_type=self.rt_w, room_number="201", status="AVAILABLE")

        self.guest_e = GuestProfile.objects.create(
            organization=self.org_a, first_name="Claire", last_name="Voyant", email="claire@guest.example"
        )

        self.admin_a = User.objects.create_user(
            username="admin_a", email="admin@meridian.example", password="Password123!",
            first_name="Alice", last_name="Admin", role="ORG_ADMIN", organization=self.org_a,
        )
        self.ceo_east = User.objects.create_user(
            username="ceo_east", email="ceo.east@meridian.example", password="Password123!",
            first_name="Evan", last_name="Exec", role="CEO", organization=self.org_a,
        )
        self.exec_assign = ExecutiveAssignment.objects.create(
            organization=self.org_a, user=self.ceo_east, role="CEO"
        )
        self.exec_assign.assigned_regions.add(self.region_east)

        self.sh_1 = User.objects.create_user(
            username="sh1", email="sh1@meridian.example", password="Password123!",
            first_name="Sarah", last_name="Holder", role="SHAREHOLDER", organization=self.org_a,
        )
        self.sh_profile_1 = ShareholderProfile.objects.create(
            organization=self.org_a, user=self.sh_1, ownership_units=1000, ownership_percentage=Decimal("12.50")
        )
        self.sh_profile_1.authorized_properties.add(self.prop_e)

        self.sh_2 = User.objects.create_user(
            username="sh2", email="sh2@meridian.example", password="Password123!",
            first_name="Mark", last_name="OtherHolder", role="SHAREHOLDER", organization=self.org_a,
        )
        self.sh_profile_2 = ShareholderProfile.objects.create(
            organization=self.org_a, user=self.sh_2, ownership_units=500, ownership_percentage=Decimal("5.00")
        )

        self.pm_e = User.objects.create_user(
            username="pm_e", email="pm.e@meridian.example", password="Password123!",
            first_name="Paula", last_name="Mgr", role="PROPERTY_MANAGER", organization=self.org_a,
        )
        self.pm_e.assigned_properties.add(self.prop_e)

        self.admin_b = User.objects.create_user(
            username="admin_b", email="admin@other.example", password="Password123!",
            first_name="Bob", last_name="Other", role="ORG_ADMIN", organization=self.org_b,
        )

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    # ------------------------------------------------------------------
    # 1. Corporate Governance, Region Scoping & Real KPI Formulas
    # ------------------------------------------------------------------

    def test_corporate_kpis_revenue_mix_region_scoping_and_empty_states(self):
        # Create reservation + folio + posted charges on East property
        res = ReservationService.create_reservation(
            organization=self.org_a,
            property_obj=self.prop_e,
            guest=self.guest_e,
            room_type_id=self.rt_e.id,
            check_in_date=date.today(),
            check_out_date=date.today() + timedelta(days=2),
            allocated_room=self.room_e1,
            idempotency_key="seg12-res-1",
        )
        res.status = "IN_HOUSE"
        res.save(update_fields=["status"])

        folio = Folio.objects.create(
            organization=self.org_a,
            property=self.prop_e,
            reservation=res,
            guest=self.guest_e,
            folio_number="FOL-BOS-1",
            total_charges=Decimal("500.00"),
            status="OPEN",
        )
        ChargeEvent.objects.create(
            organization=self.org_a, property=self.prop_e, folio=folio, guest=self.guest_e,
            event_id="EVT-RM-1", idempotency_key="idem-rm-1", source="ROOM_RATE",
            description="Room", amount=Decimal("400.00"), total_amount=Decimal("400.00"),
            status="POSTED", posted_by=self.admin_a,
        )
        ChargeEvent.objects.create(
            organization=self.org_a, property=self.prop_e, folio=folio, guest=self.guest_e,
            event_id="EVT-FB-1", idempotency_key="idem-fb-1", source="POS_RESTAURANT",
            description="Dining", amount=Decimal("100.00"), total_amount=Decimal("100.00"),
            status="POSTED", posted_by=self.admin_a,
        )

        # Cross-org region FK rejected on PropertyGroup creation
        c_admin = self._client(self.admin_a)
        bad_pg = c_admin.post(
            "/api/v1/corporate/property-groups/",
            {"region": str(self.region_b.id), "name": "Hijack", "code": "hijack"},
            format="json",
        )
        assert bad_pg.status_code == status.HTTP_400_BAD_REQUEST

        # Executive assigned to East Coast sees ONLY Meridian Boston (2 rooms, 1 occupied = 50% occ, RevPAR 250, ADR 500)
        c_ceo = self._client(self.ceo_east)
        kpi_resp = c_ceo.get("/api/v1/executive/kpis/")
        assert kpi_resp.status_code == status.HTTP_200_OK
        summary = kpi_resp.data["data"]["summary"]
        assert summary["total_properties"] == 1
        assert summary["total_rooms"] == 2
        assert summary["occupied_rooms"] == 1
        assert summary["occupancy_pct"] == 50.0
        assert summary["gross_revenue"] == 500.0
        assert summary["revpar"] == 250.0
        assert summary["adr"] == 500.0

        # Property Comparison uses identical metrics & never fabricates 0.42 gopPar
        comp_resp = c_ceo.get("/api/v1/corporate/property-comparison/")
        assert comp_resp.status_code == status.HTTP_200_OK
        assert len(comp_resp.data) == 1
        assert comp_resp.data[0]["propertyName"] == "Meridian Boston"
        assert comp_resp.data[0]["gopPar"] is None
        assert comp_resp.data[0]["expenseLedgerAvailable"] is False
        assert comp_resp.data[0]["adr"] == 500.0

        # Revenue Mix reads actual POSTED ChargeEvents (80% Room Charges, 20% Food & Beverage)
        mix_resp = c_ceo.get("/api/v1/corporate/revenue-mix/")
        assert mix_resp.status_code == status.HTTP_200_OK
        mix_by_cat = {row["category"]: row for row in mix_resp.data}
        assert mix_by_cat["Room Charges"]["amount"] == 400.0
        assert mix_by_cat["Room Charges"]["percentage"] == 80.0
        assert mix_by_cat["Food & Beverage"]["amount"] == 100.0
        assert mix_by_cat["Food & Beverage"]["percentage"] == 20.0

        # Board pack PDF generates valid PDF with real metrics
        pdf_resp = c_ceo.get("/api/v1/executive/export-board-pack/")
        assert pdf_resp.status_code == status.HTTP_200_OK
        assert pdf_resp["Content-Type"] == "application/pdf"
        assert b"Meridian Boston" in pdf_resp.content

        # Empty-state check on org_b (has property with 0 rooms, 0 revenue -> meaningful empty state, no fake values)
        c_admin_b = self._client(self.admin_b)
        empty_kpi = c_admin_b.get("/api/v1/corporate/kpis/")
        assert empty_kpi.status_code == status.HTTP_200_OK
        assert empty_kpi.data["data"]["hasData"] is False
        assert empty_kpi.data["data"]["summary"]["gross_revenue"] == 0.0
        assert empty_kpi.data["data"]["summary"]["adr"] == 0.0

    # ------------------------------------------------------------------
    # 2. Shareholder Portal Asset & Financial Perimeter
    # ------------------------------------------------------------------

    def test_shareholder_strict_perimeter_and_isolation(self):
        div_1 = DividendDistribution.objects.create(
            organization=self.org_a, shareholder=self.sh_profile_1,
            period_label="Q4 2026", amount=Decimal("12500.00"), status="DISBURSED",
        )
        div_2 = DividendDistribution.objects.create(
            organization=self.org_a, shareholder=self.sh_profile_2,
            period_label="Q4 2026", amount=Decimal("5000.00"), status="DISBURSED",
        )
        cert_report = FinancialReport.objects.create(
            organization=self.org_a, title="FY2026 Audited Statements",
            report_type="ANNUAL_REPORT", period_label="FY2026",
            publish_date=date.today(), is_certified=True,
        )
        draft_report = FinancialReport.objects.create(
            organization=self.org_a, title="Draft Internal P&L",
            report_type="PROFIT_LOSS", period_label="Q1 2027",
            publish_date=date.today(), is_certified=False,
        )

        c_sh1 = self._client(self.sh_1)

        # Shareholder 1 authorized_properties strictly limits assets to prop_e (not prop_w or prop_b)
        assets_resp = c_sh1.get("/api/v1/shareholder/assets/")
        assert assets_resp.status_code == status.HTTP_200_OK
        assert [a["id"] for a in assets_resp.data] == [str(self.prop_e.id)]

        # Own dividend list & voucher succeed; foreign shareholder voucher returns 404
        divs_resp = c_sh1.get("/api/v1/shareholder/dividends/")
        assert divs_resp.status_code == status.HTTP_200_OK
        assert [d["id"] for d in divs_resp.data["results"]] == [str(div_1.id)]
        assert c_sh1.get(f"/api/v1/shareholder/dividends/{div_1.id}/voucher-pdf/").status_code == status.HTTP_200_OK
        assert c_sh1.get(f"/api/v1/shareholder/dividends/{div_2.id}/voucher-pdf/").status_code == status.HTTP_404_NOT_FOUND

        # Certified reports visible & downloadable; uncertified drafts return 404
        rep_resp = c_sh1.get("/api/v1/shareholder/reports/")
        assert [r["id"] for r in rep_resp.data["results"]] == [str(cert_report.id)]
        assert c_sh1.get(f"/api/v1/shareholder/financials/{cert_report.id}/download/").status_code == status.HTTP_200_OK
        assert c_sh1.get(f"/api/v1/shareholder/financials/{draft_report.id}/download/").status_code == status.HTTP_404_NOT_FOUND

        # Shareholder denied unrelated guest/HR/ops mutation endpoints
        assert c_sh1.get("/api/v1/guests/").status_code == status.HTTP_403_FORBIDDEN
        assert c_sh1.get("/api/v1/hr/reports/").status_code == status.HTTP_403_FORBIDDEN
        assert c_sh1.post("/api/v1/corporate/regions/", {"name": "Hack", "code": "hack"}, format="json").status_code == status.HTTP_403_FORBIDDEN

    # ------------------------------------------------------------------
    # 3. Dynamic Pricing Priority, Conflicts, Real Occupancy & Validation
    # ------------------------------------------------------------------

    def test_dynamic_pricing_priority_conflicts_real_occupancy_and_validation(self):
        c_pm = self._client(self.pm_e)

        # Create priority=100 normal rule and priority=10 high-demand rule (with maxRate=225 clamp)
        r_low_prio = c_pm.post(
            "/api/v1/pricing/rules/",
            {"roomType": str(self.rt_e.id), "demandBand": "normal", "surgeMultiplier": "1.10", "priority": 100},
            format="json",
        )
        assert r_low_prio.status_code == status.HTTP_201_CREATED, r_low_prio.data
        # Real occupancy on rt_e: 1 OCCUPIED out of 2 rooms = 50% Booked (1/2 rooms)
        assert r_low_prio.data["occupancyPace"] == "50% Booked (1/2 rooms)"

        r_high_prio = c_pm.post(
            "/api/v1/pricing/rules/",
            {
                "roomType": str(self.rt_e.id),
                "demandBand": "high",
                "surgeMultiplier": "1.50",
                "priority": 10,
                "maxRate": "225.00",
            },
            format="json",
        )
        assert r_high_prio.status_code == status.HTTP_201_CREATED
        assert r_high_prio.data["calculatedRate"] == 225.0

        # Conflicting active rule on same (roomType, demandBand, priority) is rejected (400)
        conflict = c_pm.post(
            "/api/v1/pricing/rules/",
            {"roomType": str(self.rt_e.id), "demandBand": "high", "surgeMultiplier": "1.30", "priority": 10},
            format="json",
        )
        assert conflict.status_code == status.HTTP_400_BAD_REQUEST

        # Invalid negative surge or cross-property roomType rejected
        assert c_pm.post(
            "/api/v1/pricing/rules/",
            {"roomType": str(self.rt_e.id), "demandBand": "low", "surgeMultiplier": "-0.50", "priority": 50},
            format="json",
        ).status_code == status.HTTP_400_BAD_REQUEST
        assert c_pm.post(
            "/api/v1/pricing/rules/",
            {"roomType": str(self.rt_w.id), "demandBand": "normal", "surgeMultiplier": "1.00", "priority": 50},
            format="json",
        ).status_code == status.HTTP_403_FORBIDDEN

        # Effective rate resolves deterministically to priority=10 (225.00) over priority=100
        eff = c_pm.get("/api/v1/pricing/effective-rates/")
        assert eff.status_code == status.HTTP_200_OK
        assert len(eff.data) == 1
        assert eff.data[0]["effectiveRate"] == 225.0
        assert eff.data[0]["resolutionSource"] == "rule_priority_10"

        # Negative manual override rejected; valid manual override takes top precedence
        assert c_pm.post(
            "/api/v1/pricing/overrides/",
            {"ruleId": r_low_prio.data["id"], "overrideRate": -10},
            format="json",
        ).status_code == status.HTTP_400_BAD_REQUEST

        ov = c_pm.post(
            "/api/v1/pricing/overrides/",
            {"ruleId": r_low_prio.data["id"], "overrideRate": 310},
            format="json",
        )
        assert ov.status_code == status.HTTP_200_OK
        eff_after = c_pm.get("/api/v1/pricing/effective-rates/")
        assert eff_after.data[0]["effectiveRate"] == 310.0
        assert eff_after.data[0]["resolutionSource"] == "manual_override"

    # ------------------------------------------------------------------
    # 4. Loyalty Tiers, Empty States, Reviews & Campaign Validation
    # ------------------------------------------------------------------

    def test_loyalty_empty_states_enrollments_reviews_and_campaigns(self):
        c_pm = self._client(self.pm_e)

        # Meaningful empty state before records exist
        empty_tiers = c_pm.get("/api/v1/loyalty/tiers/")
        assert empty_tiers.status_code == status.HTTP_200_OK
        assert empty_tiers.data["hasData"] is False
        assert empty_tiers.data["totalMembers"] == 0
        assert empty_tiers.data["npsScore"] == 0

        # Enroll member (default 0 points unless specified, negative points rejected)
        assert c_pm.post(
            "/api/v1/loyalty/members/",
            {"guestName": "Bad Points", "points": -50},
            format="json",
        ).status_code == status.HTTP_400_BAD_REQUEST

        mem = c_pm.post(
            "/api/v1/loyalty/members/",
            {"propertyId": str(self.prop_e.id), "guestName": "Claire Voyant", "tier": "gold", "points": 2500},
            format="json",
        )
        assert mem.status_code == status.HTTP_201_CREATED
        assert mem.data["points"] == 2500

        # Create review with rating check (0 or 6 rejected) & respond
        assert c_pm.post(
            "/api/v1/loyalty/reviews/",
            {"reviewerName": "Claire", "rating": 6, "feedback": "Too high"},
            format="json",
        ).status_code == status.HTTP_400_BAD_REQUEST

        rev = c_pm.post(
            "/api/v1/loyalty/reviews/",
            {
                "propertyId": str(self.prop_e.id),
                "reviewerName": "Claire Voyant",
                "rating": 5,
                "stayReference": "Room 101",
                "feedback": "Wonderful stay",
            },
            format="json",
        )
        assert rev.status_code == status.HTTP_201_CREATED

        # Empty management response rejected; valid response succeeds
        assert c_pm.post(
            f"/api/v1/loyalty/{rev.data['id']}/respond/",
            {"responseText": "   "},
            format="json",
        ).status_code == status.HTTP_400_BAD_REQUEST
        ok_resp = c_pm.post(
            f"/api/v1/loyalty/{rev.data['id']}/respond/",
            {"responseText": "Thank you for staying with us."},
            format="json",
        )
        assert ok_resp.status_code == status.HTTP_200_OK

        # Campaign bounds & duplicate promoCode validation
        assert c_pm.post(
            "/api/v1/loyalty/campaigns/",
            {"name": "Over 100", "promoCode": "BAD100", "discountPercentage": 120},
            format="json",
        ).status_code == status.HTTP_400_BAD_REQUEST

        camp = c_pm.post(
            "/api/v1/loyalty/campaigns/",
            {"name": "Winter Escape", "promoCode": "WINTER20", "discountPercentage": 20},
            format="json",
        )
        assert camp.status_code == status.HTTP_201_CREATED

        dup_camp = c_pm.post(
            "/api/v1/loyalty/campaigns/",
            {"name": "Duplicate Code", "promoCode": "winter20", "discountPercentage": 15},
            format="json",
        )
        assert dup_camp.status_code == status.HTTP_400_BAD_REQUEST
