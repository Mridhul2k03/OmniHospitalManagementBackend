"""
Comprehensive Housekeeping & Maintenance Integration Tests (Segment 10B):
- Front-office checkout -> turnover housekeeping task + operational event
- Staff assignment & action-level RBAC (assign, claim_lost_found)
- Housekeeping task transitions, checklist, inspection pass/fail, and room readiness guards
- Maintenance tickets, priority escalation, technician assignment, and room maintenance blocking
- Room operational availability enforcement across reservations, check-in, transfer, and housekeeping
- Maintenance completion -> automatic DIRTY + turnover housekeeping handoff -> Room AVAILABLE
- Strict organization & property isolation across housekeeping, lost-and-found, and maintenance
"""
import pytest
from datetime import date, timedelta
from decimal import Decimal
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.guests.models import GuestProfile
from apps.operations.models import (
    HousekeepingTask,
    LostAndFoundItem,
    MaintenanceLog,
    MaintenanceTicket,
    OperationalEvent,
)
from apps.organizations.models import Organization
from apps.properties.models import Property
from apps.reservations.services import ReservationService
from apps.rooms.models import Room, RoomType


@pytest.mark.django_db
class TestHousekeepingAndMaintenanceArchitecture:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Grand Operations Group",
            code="GRANDOPS",
            contact_email="ops@grandops.example",
        )
        self.prop_a = Property.objects.create(
            organization=self.org,
            name="Grand Tower A",
            code="GTA",
            address="1 Tower Rd",
            city="Boston",
            country="US",
            contact_email="a@grandops.example",
            contact_phone="+16175550101",
        )
        self.prop_b = Property.objects.create(
            organization=self.org,
            name="Grand Annex B",
            code="GTB",
            address="2 Annex Rd",
            city="Boston",
            country="US",
            contact_email="b@grandops.example",
            contact_phone="+16175550102",
        )

        self.rt_a = RoomType.objects.create(
            property=self.prop_a, name="King", code="KNG-A", base_price=Decimal("220.00")
        )
        self.room_101 = Room.objects.create(property=self.prop_a, room_type=self.rt_a, room_number="101")
        self.room_102 = Room.objects.create(property=self.prop_a, room_type=self.rt_a, room_number="102")

        self.rt_b = RoomType.objects.create(
            property=self.prop_b, name="King B", code="KNG-B", base_price=Decimal("210.00")
        )
        self.room_b1 = Room.objects.create(property=self.prop_b, room_type=self.rt_b, room_number="201")

        self.guest = GuestProfile.objects.create(
            organization=self.org, first_name="Liam", last_name="Mercer", email="liam@guest.example"
        )

        # Users
        self.manager_a = User.objects.create_user(
            email="mgr.a@grandops.example", username="mgr_a", password="Password123!",
            organization=self.org, role="PROPERTY_MANAGER",
        )
        self.manager_a.assigned_properties.add(self.prop_a)

        self.fd_a = User.objects.create_user(
            email="fd.a@grandops.example", username="fd_a", password="Password123!",
            organization=self.org, role="FRONT_DESK",
        )
        self.fd_a.assigned_properties.add(self.prop_a)

        self.hk_a = User.objects.create_user(
            email="hk.a@grandops.example", username="hk_a", password="Password123!",
            organization=self.org, role="HOUSEKEEPING",
        )
        self.hk_a.assigned_properties.add(self.prop_a)

        self.maint_a = User.objects.create_user(
            email="maint.a@grandops.example", username="maint_a", password="Password123!",
            organization=self.org, role="MAINTENANCE",
        )
        self.maint_a.assigned_properties.add(self.prop_a)

        # Property B isolated staff
        self.hk_b = User.objects.create_user(
            email="hk.b@grandops.example", username="hk_b", password="Password123!",
            organization=self.org, role="HOUSEKEEPING",
        )
        self.hk_b.assigned_properties.add(self.prop_b)

        self.maint_b = User.objects.create_user(
            email="maint.b@grandops.example", username="maint_b", password="Password123!",
            organization=self.org, role="MAINTENANCE",
        )
        self.maint_b.assigned_properties.add(self.prop_b)

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_checkout_turnover_housekeeping_assignment_inspection_and_room_readiness(self):
        c_fd = self._client(self.fd_a)
        c_hk = self._client(self.hk_a)
        c_mgr = self._client(self.manager_a)

        today = date.today()
        res_1 = ReservationService.create_reservation(
            organization=self.org, property_obj=self.prop_a, guest=self.guest,
            room_type_id=self.rt_a.id, check_in_date=today, check_out_date=today + timedelta(days=2),
            allocated_room=self.room_101, idempotency_key="seg10b-res-1",
        )
        assert c_fd.post("/api/v1/frontoffice/check-in/", {
            "reservation_id": str(res_1.id), "room_id": str(self.room_101.id), "is_id_verified": True,
        }, format="json").status_code == status.HTTP_200_OK

        # Settle reservation folio before checkout
        from apps.billing.models import Folio
        from apps.payments.services import PaymentService
        folio_1 = Folio.objects.get(reservation=res_1)
        PaymentService.record_payment(folio=folio_1, amount=folio_1.balance, payment_method="CREDIT_CARD")

        # Checkout moves room to DIRTY & creates property-scoped turnover task + operational event
        assert c_fd.post("/api/v1/frontoffice/check-out/", {
            "reservation_id": str(res_1.id),
        }, format="json").status_code == status.HTTP_200_OK
        self.room_101.refresh_from_db()
        assert self.room_101.status == "DIRTY"

        hk_task = HousekeepingTask.objects.get(room=self.room_101, property=self.prop_a, status="dirty")
        assert OperationalEvent.objects.filter(
            organization=self.org, property=self.prop_a, channel="housekeeping", entity_id=str(hk_task.id)
        ).exists()

        # DIRTY room cannot be checked into before housekeeping completes
        res_2 = ReservationService.create_reservation(
            organization=self.org, property_obj=self.prop_a, guest=self.guest,
            room_type_id=self.rt_a.id, check_in_date=today + timedelta(days=3), check_out_date=today + timedelta(days=5),
            idempotency_key="seg10b-res-2",
        )
        dirty_checkin = c_fd.post("/api/v1/frontoffice/check-in/", {
            "reservation_id": str(res_2.id), "room_id": str(self.room_101.id), "is_id_verified": True,
        }, format="json")
        assert dirty_checkin.status_code == status.HTTP_400_BAD_REQUEST

        # Action-level permission: HOUSEKEEPING attendant cannot call /assign/; manager can
        assert c_hk.post(f"/api/v1/housekeeping/tasks/{hk_task.id}/assign/", {
            "assignedToId": str(self.hk_a.id),
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        assign_res = c_mgr.post(f"/api/v1/housekeeping/tasks/{hk_task.id}/assign/", {
            "assignedToId": str(self.hk_a.id),
            "priority": "urgent",
        }, format="json")
        assert assign_res.status_code == status.HTTP_200_OK
        assert assign_res.data["status"] == "assigned"
        assert assign_res.data["assignedToId"] == str(self.hk_a.id)

        # Cross-property staff assignment is rejected
        bad_assign = c_mgr.post(f"/api/v1/housekeeping/tasks/{hk_task.id}/assign/", {
            "assignedToId": str(self.hk_b.id),
        }, format="json")
        assert bad_assign.status_code == status.HTTP_403_FORBIDDEN

        # Cleaning -> checklist -> inspection fail -> dirty -> restart -> ready (AVAILABLE)
        assert c_hk.patch(f"/api/v1/housekeeping/tasks/{hk_task.id}/", {"status": "cleaning_started"}, format="json").status_code == 200
        assert c_hk.post(f"/api/v1/housekeeping/tasks/{hk_task.id}/checklist/", {
            "status": "inspection", "checklist": {"c1": True, "c2": True, "c3": True},
        }, format="json").status_code == 200
        self.room_101.refresh_from_db()
        assert self.room_101.status == "INSPECTION"

        # Inspection failed reverts room to DIRTY
        fail_res = c_fd.patch(f"/api/v1/housekeeping/tasks/{hk_task.id}/", {
            "status": "inspected_failed", "notes": "Dust on desk",
        }, format="json")
        assert fail_res.status_code == status.HTTP_200_OK
        self.room_101.refresh_from_db()
        assert self.room_101.status == "DIRTY"

        # Restart and pass -> AVAILABLE
        assert c_hk.patch(f"/api/v1/housekeeping/tasks/{hk_task.id}/", {"status": "cleaning_started"}, format="json").status_code == 200
        assert c_hk.patch(f"/api/v1/housekeeping/tasks/{hk_task.id}/", {"status": "ready"}, format="json").status_code == 200
        self.room_101.refresh_from_db()
        assert self.room_101.status == "AVAILABLE"

        # Illegal backward transition (ready -> dirty directly) is rejected
        assert c_hk.patch(f"/api/v1/housekeeping/tasks/{hk_task.id}/", {"status": "dirty"}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Now res_2 can cleanly check into Room 101
        assert c_fd.post("/api/v1/frontoffice/check-in/", {
            "reservation_id": str(res_2.id), "room_id": str(self.room_101.id), "is_id_verified": True,
        }, format="json").status_code == status.HTTP_200_OK

    def test_maintenance_blocks_room_assignment_and_restores_via_housekeeping(self):
        c_mgr = self._client(self.manager_a)
        c_fd = self._client(self.fd_a)
        c_hk = self._client(self.hk_a)
        c_maint = self._client(self.maint_a)

        # Create room-blocking critical maintenance ticket on Room 102
        t_res = c_mgr.post("/api/v1/maintenance/tickets/", {
            "propertyId": str(self.prop_a.id),
            "roomNumber": "102",
            "title": "HVAC Compressor Failure",
            "category": "hvac",
            "priority": "critical",
            "blockRoom": True,
        }, format="json")
        assert t_res.status_code == status.HTTP_201_CREATED
        ticket_id = t_res.data["id"]
        assert t_res.data["blocksRoom"] is True
        self.room_102.refresh_from_db()
        assert self.room_102.status == "MAINTENANCE"

        today = date.today()
        # 1. Reservation explicitly allocating Room 102 is blocked
        bad_res = c_fd.post("/api/v1/reservations/", {
            "property_id": str(self.prop_a.id),
            "guest_id": str(self.guest.id),
            "room_type_id": str(self.rt_a.id),
            "room_id": str(self.room_102.id),
            "check_in_date": (today + timedelta(days=1)).strftime("%Y-%m-%d"),
            "check_out_date": (today + timedelta(days=3)).strftime("%Y-%m-%d"),
        }, format="json")
        assert bad_res.status_code == status.HTTP_400_BAD_REQUEST

        # 2. Front-office check-in & room transfer into Room 102 are blocked
        res_ok = ReservationService.create_reservation(
            organization=self.org, property_obj=self.prop_a, guest=self.guest,
            room_type_id=self.rt_a.id, check_in_date=today, check_out_date=today + timedelta(days=2),
            allocated_room=self.room_101, idempotency_key="seg10b-maint-res",
        )
        assert c_fd.post("/api/v1/frontoffice/check-in/", {
            "reservation_id": str(res_ok.id), "room_id": str(self.room_102.id),
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Direct room transition to AVAILABLE is blocked while maintenance ticket is open
        assert c_mgr.post(f"/api/v1/rooms/{self.room_102.id}/status-transition/", {
            "status": "AVAILABLE",
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Housekeeping cannot mark a maintenance-blocked room ready/AVAILABLE
        hk_blocked = c_hk.post("/api/v1/housekeeping/tasks/", {
            "roomId": str(self.room_102.id), "status": "cleaning_started",
        }, format="json")
        assert hk_blocked.status_code == status.HTTP_201_CREATED
        assert c_hk.patch(f"/api/v1/housekeeping/tasks/{hk_blocked.data['id']}/", {
            "status": "ready",
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Action-level permission: MAINTENANCE technician cannot dispatch/assign tickets; manager can
        assert c_maint.post(f"/api/v1/maintenance/tickets/{ticket_id}/assign/", {
            "technicianId": str(self.maint_a.id),
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        assign_res = c_mgr.post(f"/api/v1/maintenance/tickets/{ticket_id}/assign/", {
            "technicianId": str(self.maint_a.id),
            "priority": "emergency",
        }, format="json")
        assert assign_res.status_code == status.HTTP_200_OK
        assert assign_res.data["status"] == "in_progress"
        assert assign_res.data["priority"] == "emergency"
        assert assign_res.data["technicianId"] == str(self.maint_a.id)

        # Technician completes ticket -> room automatically moves MAINTENANCE -> DIRTY & queues housekeeping task
        done_res = c_maint.patch(f"/api/v1/maintenance/tickets/{ticket_id}/", {
            "status": "completed",
            "resolutionNotes": "Replaced compressor capacitor",
        }, format="json")
        assert done_res.status_code == status.HTTP_200_OK
        self.room_102.refresh_from_db()
        assert self.room_102.status == "DIRTY"
        assert MaintenanceLog.objects.filter(ticket_id=ticket_id).count() >= 3

        # Now housekeeping completes turnover -> Room 102 becomes AVAILABLE and can check in
        assert c_hk.patch(f"/api/v1/housekeeping/tasks/{hk_blocked.data['id']}/", {
            "status": "ready",
        }, format="json").status_code == status.HTTP_200_OK
        self.room_102.refresh_from_db()
        assert self.room_102.status == "AVAILABLE"

    def test_lost_and_found_workflow_action_rbac_and_property_isolation(self):
        c_hk_a = self._client(self.hk_a)
        c_fd_a = self._client(self.fd_a)
        c_hk_b = self._client(self.hk_b)
        c_maint_b = self._client(self.maint_b)
        c_mgr_a = self._client(self.manager_a)

        # Housekeeping logs found item in Room 101 (Property A)
        lf_res = c_hk_a.post("/api/v1/housekeeping/lost-found/", {
            "propertyId": str(self.prop_a.id),
            "roomId": str(self.room_101.id),
            "itemDescription": "Silver Leica Camera",
            "category": "electronics",
            "locationFound": "Room 101 Safe",
        }, format="json")
        assert lf_res.status_code == status.HTTP_201_CREATED
        lf_id = lf_res.data["id"]

        # Action-level permission: HOUSEKEEPING cannot claim/release lost-and-found items; FRONT_DESK can
        assert c_hk_a.post(f"/api/v1/housekeeping/lost-found/{lf_id}/claim/", {
            "claimantName": "Liam Mercer",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        claim_ok = c_fd_a.post(f"/api/v1/housekeeping/lost-found/{lf_id}/claim/", {
            "claimantName": "Liam Mercer",
            "claimantContact": "+16175550999",
        }, format="json")
        assert claim_ok.status_code == status.HTTP_200_OK
        assert claim_ok.data["status"] == "claimed"

        # Duplicate claim rejected cleanly
        assert c_fd_a.post(f"/api/v1/housekeeping/lost-found/{lf_id}/claim/", {
            "claimantName": "Imposter",
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Create MaintenanceTicket in Property A and verify Property B isolation
        t_a = c_mgr_a.post("/api/v1/maintenance/tickets/", {
            "propertyId": str(self.prop_a.id),
            "roomNumber": "101",
            "title": "Leaky Faucet",
        }, format="json")
        assert t_a.status_code == status.HTTP_201_CREATED
        t_a_id = t_a.data["id"]

        hk_a = c_hk_a.post("/api/v1/housekeeping/tasks/", {
            "roomId": str(self.room_101.id), "taskType": "deep_clean",
        }, format="json")
        assert hk_a.status_code == status.HTTP_201_CREATED

        # Property B staff cannot see or mutate Property A tasks, lost-and-found, or maintenance tickets
        assert len(c_hk_b.get("/api/v1/housekeeping/tasks/").data) == 0
        assert len(c_hk_b.get("/api/v1/housekeeping/lost-found/").data) == 0
        assert len(c_maint_b.get("/api/v1/maintenance/tickets/").data) == 0
        assert c_hk_b.patch(f"/api/v1/housekeeping/tasks/{hk_a.data['id']}/", {"status": "cleaning_started"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert c_maint_b.patch(f"/api/v1/maintenance/tickets/{t_a_id}/", {"status": "in_progress"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert c_maint_b.post("/api/v1/maintenance/tickets/", {
            "propertyId": str(self.prop_a.id), "title": "Cross-property probe",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

    def test_maintenance_urgent_priority_and_frontend_payload_compatibility(self):
        c_mgr = self._client(self.manager_a)
        res = c_mgr.post("/api/v1/maintenance/tickets/", {
            "propertyId": str(self.prop_a.id),
            "area": "102",
            "location": "102",
            "title": "issue",
            "category": "plumbing",
            "description": "Logged via Engineering Dispatch Board",
            "estimatedCost": 0,
            "priority": "urgent",
            "status": "reported",
        }, format="json")
        assert res.status_code == status.HTTP_201_CREATED
        assert res.data["priority"] == "urgent"
        assert res.data["area"] == "102"
        assert res.data["category"] == "plumbing"
        assert res.data["status"] == "open"
        assert res.data["estimatedCost"] == 0.0

        # Invalid priorities are still rejected cleanly
        bad = c_mgr.post("/api/v1/maintenance/tickets/", {
            "propertyId": str(self.prop_a.id),
            "title": "Bad priority",
            "priority": "invalid_priority",
        }, format="json")
        assert bad.status_code == status.HTTP_400_BAD_REQUEST
