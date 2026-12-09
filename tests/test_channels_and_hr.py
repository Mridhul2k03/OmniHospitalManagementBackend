"""
Comprehensive OTA Channels & Human Resources Integration Tests (Segment 10F):
- OTA channel configuration lifecycle (no fake 'synced' state, local config only)
- Room type and rate plan mapping with strict property ownership & rateMultiplier validation
- External sync boundary (POST /api/v1/channels/sync/ returns 501 EXTERNAL_INTEGRATION_NOT_CONFIGURED)
- HR staff attendance recording, employee property membership check, duplicate on_duty guard
- Attendance state machine transitions and automatic clock-in / clock-out timestamps
- Employee PII masking for viewers outside EMPLOYEE_PII_ROLES & RBAC boundaries
- Property-scoped HR attendance reporting (GET /api/v1/hr/reports/)
"""
from datetime import date
from decimal import Decimal
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.operations.models import ChannelMapping, OTAChannel, StaffAttendance
from apps.organizations.models import Organization
from apps.platform_admin.models import PlatformAuditLog
from apps.properties.models import Property
from apps.rooms.models import RatePlan, RoomType


@pytest.mark.django_db
class TestOTAChannelsAndHumanResources:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Apex Hospitality Group",
            code="APEX",
            contact_email="ops@apex.example",
        )
        self.prop_a = Property.objects.create(
            organization=self.org,
            name="Apex Grand",
            code="APX-A",
            address="100 Main St",
            city="Austin",
            country="US",
            contact_email="a@apex.example",
            contact_phone="+15125550101",
        )
        self.prop_b = Property.objects.create(
            organization=self.org,
            name="Apex Lake",
            code="APX-B",
            address="200 Lake Rd",
            city="Austin",
            country="US",
            contact_email="b@apex.example",
            contact_phone="+15125550102",
        )

        self.rt_a = RoomType.objects.create(
            property=self.prop_a, name="Deluxe King", code="DLX-A", base_price=Decimal("220.00")
        )
        self.rp_a = RatePlan.objects.create(
            property=self.prop_a, room_type=self.rt_a, name="Best Available Rate", code="BAR-A"
        )
        self.rt_b = RoomType.objects.create(
            property=self.prop_b, name="Lake Suite", code="LKS-B", base_price=Decimal("340.00")
        )
        self.rp_b = RatePlan.objects.create(
            property=self.prop_b, room_type=self.rt_b, name="Lakefront BAR", code="BAR-B"
        )

        self.ops_dir = User.objects.create_user(
            username="dir@apex.example",
            email="dir@apex.example",
            password="Password123!",
            first_name="Diana",
            last_name="Director",
            role="OPERATIONS_DIRECTOR",
            organization=self.org,
        )
        self.ops_dir.assigned_properties.add(self.prop_a)

        self.mgr_b = User.objects.create_user(
            username="mgrb@apex.example",
            email="mgrb@apex.example",
            password="Password123!",
            first_name="Bob",
            last_name="ManagerB",
            role="PROPERTY_MANAGER",
            organization=self.org,
        )
        self.mgr_b.assigned_properties.add(self.prop_b)

        self.hr_a = User.objects.create_user(
            username="hr@apex.example",
            email="hr@apex.example",
            password="Password123!",
            first_name="Hannah",
            last_name="HR",
            role="HR",
            organization=self.org,
        )
        self.hr_a.assigned_properties.add(self.prop_a)

        self.emp_a = User.objects.create_user(
            username="desk_a@apex.example",
            email="desk_a@apex.example",
            password="Password123!",
            first_name="David",
            last_name="Rivera",
            role="FRONT_DESK",
            organization=self.org,
        )
        self.emp_a.assigned_properties.add(self.prop_a)

        self.emp_b = User.objects.create_user(
            username="hk_b@apex.example",
            email="hk_b@apex.example",
            password="Password123!",
            first_name="Elena",
            last_name="Morales",
            role="HOUSEKEEPING",
            organization=self.org,
        )
        self.emp_b.assigned_properties.add(self.prop_b)

        self.shareholder = User.objects.create_user(
            username="sh@apex.example",
            email="sh@apex.example",
            password="Password123!",
            first_name="Sam",
            last_name="Shareholder",
            role="SHAREHOLDER",
            organization=self.org,
        )

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    # ------------------------------------------------------------------
    # OTA CHANNELS TESTS
    # ------------------------------------------------------------------

    def test_ota_channel_configuration_and_mappings(self):
        client = self._client(self.ops_dir)

        # Even if caller submits status='synced', backend refuses fake sync and sets 'configured'
        resp = client.post(
            "/api/v1/channels/",
            {
                "propertyId": str(self.prop_a.id),
                "channelName": "Booking.com",
                "providerCode": "booking-com",
                "status": "synced",
            },
            format="json",
        )
        assert resp.status_code == status.HTTP_201_CREATED, resp.data
        assert resp.data["status"] == "configured"
        assert resp.data["externalIntegrationConfigured"] is False
        ch_id = resp.data["id"]

        # Direct PATCH to 'synced' is explicitly rejected
        bad_patch = client.patch(f"/api/v1/channels/{ch_id}/", {"status": "synced"}, format="json")
        assert bad_patch.status_code == status.HTTP_400_BAD_REQUEST

        # Valid local activation ('active' config state, not fake 'synced')
        ok_patch = client.patch(f"/api/v1/channels/{ch_id}/", {"status": "active"}, format="json")
        assert ok_patch.status_code == status.HTTP_200_OK
        assert ok_patch.data["status"] == "active"

        # Valid same-property room type + rate plan mapping
        map_resp = client.post(
            f"/api/v1/channels/{ch_id}/mappings/",
            {
                "pmsRoomTypeId": str(self.rt_a.id),
                "pmsName": "Deluxe King",
                "otaRoomCode": "BKG-DLX-K",
                "pmsRatePlanId": str(self.rp_a.id),
                "otaRateCode": "BKG-BAR",
                "rateMultiplier": "1.15",
            },
            format="json",
        )
        assert map_resp.status_code == status.HTTP_201_CREATED, map_resp.data
        assert map_resp.data["pmsRatePlanId"] == str(self.rp_a.id)
        assert map_resp.data["otaRateCode"] == "BKG-BAR"
        assert map_resp.data["rateMultiplier"] == 1.15

        # Cross-property RoomType or RatePlan must fail with 403
        cross_rt = client.post(
            f"/api/v1/channels/{ch_id}/mappings/",
            {
                "pmsRoomTypeId": str(self.rt_b.id),
                "otaRoomCode": "BKG-X",
                "rateMultiplier": "1.00",
            },
            format="json",
        )
        assert cross_rt.status_code == status.HTTP_403_FORBIDDEN

        cross_rp = client.post(
            f"/api/v1/channels/{ch_id}/mappings/",
            {
                "pmsRoomTypeId": str(self.rt_a.id),
                "pmsRatePlanId": str(self.rp_b.id),
                "otaRoomCode": "BKG-X2",
            },
            format="json",
        )
        assert cross_rp.status_code == status.HTTP_403_FORBIDDEN

        # Zero / negative rateMultiplier is rejected
        bad_mult = client.post(
            f"/api/v1/channels/{ch_id}/mappings/",
            {"pmsRoomTypeId": str(self.rt_a.id), "otaRoomCode": "BKG-Z", "rateMultiplier": "0"},
            format="json",
        )
        assert bad_mult.status_code == status.HTTP_400_BAD_REQUEST

        # Property B manager cannot see Property A channels or mappings
        mgr_b_client = self._client(self.mgr_b)
        assert mgr_b_client.get("/api/v1/channels/").data == []
        assert mgr_b_client.get(f"/api/v1/channels/{ch_id}/mappings/").data == []

    def test_ota_sync_returns_501_instead_of_faking_external_sync(self):
        ch = OTAChannel.objects.create(
            organization=self.org,
            property=self.prop_a,
            channel_name="Expedia",
            provider_code="expedia",
            is_enabled=True,
            status="configured",
        )
        ChannelMapping.objects.create(
            organization=self.org,
            property=self.prop_a,
            channel=ch,
            pms_room_type_id=str(self.rt_a.id),
            pms_name="Deluxe King",
            ota_room_code="EXP-DLX",
        )

        client = self._client(self.ops_dir)
        sync_resp = client.post(
            "/api/v1/channels/sync/",
            {"propertyId": str(self.prop_a.id)},
            format="json",
        )
        assert sync_resp.status_code == status.HTTP_501_NOT_IMPLEMENTED, sync_resp.data

        ch.refresh_from_db()
        assert ch.status == "configured"
        assert ch.last_sync_at == ""
        assert PlatformAuditLog.objects.filter(action="OTA_SYNC_UNCONFIGURED", resource_id=str(ch.id)).exists()

    # ------------------------------------------------------------------
    # HUMAN RESOURCES TESTS
    # ------------------------------------------------------------------

    def test_hr_attendance_validation_transitions_and_reporting(self):
        hr_client = self._client(self.hr_a)
        today_str = date.today().isoformat()

        # Cross-property employee assignment is rejected
        cross_emp = hr_client.post(
            "/api/v1/hr/staff/",
            {
                "propertyId": str(self.prop_a.id),
                "userId": str(self.emp_b.id),
                "department": "Housekeeping",
                "status": "on_duty",
            },
            format="json",
        )
        assert cross_emp.status_code == status.HTTP_403_FORBIDDEN

        # Create initial off_duty attendance for emp_a
        create_resp = hr_client.post(
            "/api/v1/hr/staff/",
            {
                "propertyId": str(self.prop_a.id),
                "userId": str(self.emp_a.id),
                "department": "Front Office",
                "attendanceDate": today_str,
                "status": "off_duty",
            },
            format="json",
        )
        assert create_resp.status_code == status.HTTP_201_CREATED, create_resp.data
        rec_id = create_resp.data["id"]
        assert create_resp.data["name"] == "David Rivera"
        assert create_resp.data["userId"] == str(self.emp_a.id)

        # Invalid direct jump off_duty -> break is rejected
        bad_trans = hr_client.patch(f"/api/v1/hr/staff/{rec_id}/", {"status": "break"}, format="json")
        assert bad_trans.status_code == status.HTTP_400_BAD_REQUEST

        # Valid clock-in: off_duty -> on_duty auto-populates clockInTime
        clock_in = hr_client.patch(f"/api/v1/hr/staff/{rec_id}/", {"status": "on_duty"}, format="json")
        assert clock_in.status_code == status.HTTP_200_OK
        assert clock_in.data["status"] == "on_duty"
        assert clock_in.data["clockInTime"] != ""

        # Duplicate simultaneous on_duty record for same employee & date is rejected
        dup_clock_in = hr_client.post(
            "/api/v1/hr/staff/",
            {
                "propertyId": str(self.prop_a.id),
                "userId": str(self.emp_a.id),
                "department": "Front Office",
                "attendanceDate": today_str,
                "status": "on_duty",
            },
            format="json",
        )
        assert dup_clock_in.status_code == status.HTTP_400_BAD_REQUEST

        # Valid break and clock-out: on_duty -> break -> off_duty auto-populates clockOutTime
        on_break = hr_client.patch(f"/api/v1/hr/staff/{rec_id}/", {"status": "break"}, format="json")
        assert on_break.status_code == status.HTTP_200_OK
        clock_out = hr_client.patch(f"/api/v1/hr/staff/{rec_id}/", {"status": "off_duty"}, format="json")
        assert clock_out.status_code == status.HTTP_200_OK
        assert clock_out.data["clockOutTime"] != ""

        # Property B record for cross-property report isolation check
        StaffAttendance.objects.create(
            organization=self.org,
            property=self.prop_b,
            user=self.emp_b,
            name="Elena Morales",
            department="Housekeeping",
            role="HOUSEKEEPING",
            status="on_duty",
            attendance_date=date.today(),
        )

        # Authorized HR report sees Property A only (1 record)
        rep_resp = hr_client.get(f"/api/v1/hr/reports/?attendanceDate={today_str}")
        assert rep_resp.status_code == status.HTTP_200_OK, rep_resp.data
        assert rep_resp.data["totalRecords"] == 1
        assert rep_resp.data["statusBreakdown"] == {"off_duty": 1}
        assert PlatformAuditLog.objects.filter(action="HR_ATTENDANCE_REPORT_VIEWED").exists()

    def test_hr_employee_pii_masking_and_rbac_boundaries(self):
        StaffAttendance.objects.create(
            organization=self.org,
            property=self.prop_a,
            user=self.emp_a,
            name="David Rivera",
            department="Front Office",
            role="FRONT_DESK",
            status="on_duty",
            attendance_date=date.today(),
        )

        # SHAREHOLDER can read masked summary list, cannot view PII, cannot mutate, cannot view HR reports
        sh_client = self._client(self.shareholder)
        list_resp = sh_client.get("/api/v1/hr/staff/")
        assert list_resp.status_code == status.HTTP_200_OK
        assert len(list_resp.data) == 1
        assert list_resp.data[0]["name"] == "D*** R***"
        assert list_resp.data[0]["userId"] is None

        sh_post = sh_client.post(
            "/api/v1/hr/staff/",
            {"propertyId": str(self.prop_a.id), "name": "New Hire", "department": "FO"},
            format="json",
        )
        assert sh_post.status_code == status.HTTP_403_FORBIDDEN

        sh_report = sh_client.get("/api/v1/hr/reports/")
        assert sh_report.status_code == status.HTTP_403_FORBIDDEN

        # Non-HR operational staff (FRONT_DESK / HOUSEKEEPING) cannot access HR endpoints
        desk_client = self._client(self.emp_a)
        assert desk_client.get("/api/v1/hr/staff/").status_code == status.HTTP_403_FORBIDDEN
        assert desk_client.get("/api/v1/hr/reports/").status_code == status.HTTP_403_FORBIDDEN
