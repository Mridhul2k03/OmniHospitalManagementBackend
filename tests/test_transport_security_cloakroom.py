"""
Comprehensive Transport, Security & Cloakroom Integration Tests (Segment 10C):
- Vehicles, drivers, transport vendors, dispatch validation, and trip status transitions
- Guest transport billing -> centralized Folio integration + duplicate-billing prevention
- Security gate entry/exit transitions, double-exit blocking, and operational events
- Cloakroom deposit/release workflows and double-release blocking
- Visitor & guest PII masking for non-PII-cleared roles (Shareholder)
- Strict property isolation, role/action RBAC, and WebSocket channel authorization
"""
import asyncio
import pytest
from datetime import date, timedelta
from decimal import Decimal
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import ChargeEvent
from apps.billing.services import FolioService
from apps.guests.models import GuestProfile
from apps.operations.consumers import HMOSGatewayConsumer
from apps.operations.models import CloakroomSection, CloakroomSlot, OperationalEvent, TransportTrip, TransportVehicle
from apps.organizations.models import Organization
from apps.properties.models import Property
from apps.reservations.services import ReservationService
from apps.rooms.models import Room, RoomType


@pytest.mark.django_db
class TestTransportSecurityCloakroomArchitecture:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Apex Hospitality Transit",
            code="APEXTR",
            contact_email="ops@apextr.example",
        )
        self.prop_a = Property.objects.create(
            organization=self.org, name="Apex Harbor", code="APX-A",
            address="1 Harbor Dr", city="Miami", country="US",
            contact_email="a@apextr.example", contact_phone="+13055550101",
        )
        self.prop_b = Property.objects.create(
            organization=self.org, name="Apex Midtown", code="APX-B",
            address="2 Midtown Ave", city="Miami", country="US",
            contact_email="b@apextr.example", contact_phone="+13055550102",
        )

        self.rt_a = RoomType.objects.create(
            property=self.prop_a, name="Suite", code="STE-A", base_price=Decimal("350.00")
        )
        self.room_505 = Room.objects.create(property=self.prop_a, room_type=self.rt_a, room_number="505")
        self.guest = GuestProfile.objects.create(
            organization=self.org, first_name="Marcus", last_name="Sterling", email="marcus@guest.example"
        )
        res_a = ReservationService.create_reservation(
            organization=self.org, property_obj=self.prop_a, guest=self.guest,
            room_type_id=self.rt_a.id, check_in_date=date.today(), check_out_date=date.today() + timedelta(days=2),
            allocated_room=self.room_505, idempotency_key="seg10c-res-a",
        )
        self.folio_a = FolioService.get_or_create_folio(res_a)
        ChargeEvent.objects.filter(folio=self.folio_a).delete()
        self.folio_a.recalculate_balance()

        # Users
        self.dispatcher_a = User.objects.create_user(
            email="disp.a@apextr.example", username="disp_a", password="Password123!",
            organization=self.org, role="TRANSPORT_DISPATCHER",
        )
        self.dispatcher_a.assigned_properties.add(self.prop_a)

        self.driver_a_user = User.objects.create_user(
            email="drv.a@apextr.example", username="drv_a", password="Password123!",
            organization=self.org, role="DRIVER", first_name="Carlos", last_name="Mendez",
        )
        self.driver_a_user.assigned_properties.add(self.prop_a)

        self.vendor_user = User.objects.create_user(
            email="vendor@apextr.example", username="vendor_a", password="Password123!",
            organization=self.org, role="TRANSPORT_VENDOR",
        )
        self.vendor_user.assigned_properties.add(self.prop_a)

        self.security_a = User.objects.create_user(
            email="sec.a@apextr.example", username="sec_a", password="Password123!",
            organization=self.org, role="SECURITY_STAFF",
        )
        self.security_a.assigned_properties.add(self.prop_a)

        self.security_b = User.objects.create_user(
            email="sec.b@apextr.example", username="sec_b", password="Password123!",
            organization=self.org, role="SECURITY_STAFF",
        )
        self.security_b.assigned_properties.add(self.prop_b)

        self.hk_a = User.objects.create_user(
            email="hk.a@apextr.example", username="hk_a", password="Password123!",
            organization=self.org, role="HOUSEKEEPING",
        )
        self.hk_a.assigned_properties.add(self.prop_a)

        self.shareholder = User.objects.create_user(
            email="sh@apextr.example", username="sh_apx", password="Password123!",
            organization=self.org, role="SHAREHOLDER",
        )

        self.admin = User.objects.create_user(
            email="admin@apextr.example", username="admin_apx", password="Password123!",
            organization=self.org, role="ORG_ADMIN",
        )

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_transport_fleet_vendor_dispatch_transitions_and_folio_billing(self):
        c_disp = self._client(self.dispatcher_a)
        c_drv = self._client(self.driver_a_user)
        c_vnd = self._client(self.vendor_user)
        c_admin = self._client(self.admin)

        # Create active & maintenance vehicles + vendor-owned vehicle in Property A, plus Property B vehicle
        v_ok = c_disp.post("/api/v1/transport/vehicles/", {
            "propertyId": str(self.prop_a.id),
            "name": "Mercedes S-Class",
            "licensePlate": "MIA-101",
            "category": "limousine",
            "vendorUserId": str(self.vendor_user.id),
            "vendorName": "Apex Premier Fleet",
        }, format="json")
        assert v_ok.status_code == status.HTTP_201_CREATED

        v_maint = c_disp.post("/api/v1/transport/vehicles/", {
            "propertyId": str(self.prop_a.id),
            "name": "Sprinter Van #2",
            "licensePlate": "MIA-999",
            "status": "maintenance",
        }, format="json")
        assert v_maint.status_code == status.HTTP_201_CREATED

        v_prop_b = c_admin.post("/api/v1/transport/vehicles/", {
            "propertyId": str(self.prop_b.id),
            "name": "Midtown Sedan",
            "licensePlate": "MID-202",
        }, format="json")
        assert v_prop_b.status_code == status.HTTP_201_CREATED

        # Register Driver A in Property A
        drv_res = c_disp.post("/api/v1/transport/drivers/", {
            "propertyId": str(self.prop_a.id),
            "employeeId": str(self.driver_a_user.id),
            "licenseNumber": "FL-DRV-8821",
            "phone": "+13055557777",
            "assignedVehicleId": v_ok.data["id"],
        }, format="json")
        assert drv_res.status_code == status.HTTP_201_CREATED

        # TRANSPORT_VENDOR sees only vendor-linked vehicle & cannot dispatch/create trips
        vnd_fleet = c_vnd.get("/api/v1/transport/vehicles/")
        assert vnd_fleet.status_code == status.HTTP_200_OK
        assert len(vnd_fleet.data) == 1
        assert vnd_fleet.data[0]["licensePlate"] == "MIA-101"
        assert c_vnd.post("/api/v1/transport/trips/", {}, format="json").status_code == status.HTTP_403_FORBIDDEN

        # Dispatcher creates guest airport pickup trip
        trip_res = c_disp.post("/api/v1/transport/trips/", {
            "propertyId": str(self.prop_a.id),
            "guestName": "Marcus Sterling",
            "roomNumber": "505",
            "pickupLocation": "MIA Terminal E",
            "dropoffLocation": "Apex Harbor",
            "fare": "85.00",
        }, format="json")
        assert trip_res.status_code == status.HTTP_201_CREATED
        trip_id = trip_res.data["id"]

        # Reject dispatching a vehicle in 'maintenance' (400) or from Property B (403)
        assert c_disp.post(f"/api/v1/transport/trips/{trip_id}/dispatch/", {
            "vehicleId": v_maint.data["id"],
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST
        assert c_disp.post(f"/api/v1/transport/trips/{trip_id}/dispatch/", {
            "vehicleId": v_prop_b.data["id"],
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        # Valid dispatch
        disp_ok = c_disp.post(f"/api/v1/transport/trips/{trip_id}/dispatch/", {
            "vehicleId": v_ok.data["id"],
            "driverId": drv_res.data["id"],
        }, format="json")
        assert disp_ok.status_code == status.HTTP_200_OK
        assert disp_ok.data["status"] == "assigned"
        assert disp_ok.data["vendorName"] == "Apex Premier Fleet"

        # DRIVER cannot dispatch or bill folios (403), but CAN transition trip status cleanly
        assert c_drv.post(f"/api/v1/transport/trips/{trip_id}/dispatch/", {}, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert c_drv.post(f"/api/v1/transport/trips/{trip_id}/folio/", {"roomNumber": "505"}, format="json").status_code == status.HTTP_403_FORBIDDEN

        assert c_drv.patch(f"/api/v1/transport/trips/{trip_id}/", {"status": "en_route_pickup"}, format="json").status_code == status.HTTP_200_OK
        assert c_drv.patch(f"/api/v1/transport/trips/{trip_id}/", {"status": "in_transit"}, format="json").status_code == status.HTTP_200_OK
        done_trip = c_drv.patch(f"/api/v1/transport/trips/{trip_id}/", {"status": "completed"}, format="json")
        assert done_trip.status_code == status.HTTP_200_OK
        assert done_trip.data["actualPickupTime"] is not None
        assert done_trip.data["actualDropoffTime"] is not None

        # Illegal backward transition from terminal 'completed' rejected
        assert c_disp.patch(f"/api/v1/transport/trips/{trip_id}/", {"status": "assigned"}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Bill trip to guest folio (with duplicate protection)
        bill_res = c_disp.post(f"/api/v1/transport/trips/{trip_id}/folio/", {
            "roomNumber": "505",
            "idempotencyKey": "trp-folio-101",
        }, format="json")
        assert bill_res.status_code == status.HTTP_200_OK
        assert bill_res.data["folioId"] == str(self.folio_a.id)
        assert bill_res.data["totalCharged"] == 85.0
        self.folio_a.refresh_from_db()
        assert self.folio_a.total_charges == Decimal("85.00")

        # Duplicate billing with different key blocked; matching key is idempotent
        assert c_disp.post(f"/api/v1/transport/trips/{trip_id}/folio/", {
            "roomNumber": "505",
            "idempotencyKey": "trp-folio-second",
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST
        replay = c_disp.post(f"/api/v1/transport/trips/{trip_id}/folio/", {
            "roomNumber": "505",
            "idempotencyKey": "trp-folio-101",
        }, format="json")
        assert replay.status_code == status.HTTP_200_OK
        assert replay.data.get("idempotent") is True
        assert ChargeEvent.objects.filter(folio=self.folio_a, status="POSTED").count() == 1

    def test_security_gate_cloakroom_pii_masking_and_property_isolation(self):
        c_sec_a = self._client(self.security_a)
        c_sec_b = self._client(self.security_b)
        c_hk = self._client(self.hk_a)
        c_sh = self._client(self.shareholder)

        # 1. Security Gate Entry & Exit
        gate_res = c_sec_a.post("/api/v1/security/gate-logs/", {
            "propertyId": str(self.prop_a.id),
            "visitorName": "Elena Rostova",
            "visitorPhone": "+12125559988",
            "purpose": "Vendor Delivery",
            "hostOrDestination": "Room 505",
            "vehiclePlate": "NYC-774",
            "idVerified": True,
        }, format="json")
        assert gate_res.status_code == status.HTTP_201_CREATED
        assert gate_res.data["visitorName"] == "Elena Rostova"
        assert gate_res.data["visitorPhone"] == "+12125559988"
        gate_id = gate_res.data["id"]

        # Housekeeping denied security gate & cloakroom access (403)
        assert c_hk.get("/api/v1/security/gate-logs/").status_code == status.HTTP_403_FORBIDDEN
        assert c_hk.get("/api/v1/cloakroom/tickets/").status_code == status.HTTP_403_FORBIDDEN

        # Shareholder read-only sees MASKED visitor PII
        sh_gates = c_sh.get("/api/v1/security/gate-logs/")
        assert sh_gates.status_code == status.HTTP_200_OK
        assert sh_gates.data[0]["visitorName"] == "E*** R***"
        assert sh_gates.data[0]["visitorPhone"] == "***9988"
        assert sh_gates.data[0]["vehiclePlate"] == "***-774"
        assert sh_gates.data[0]["hostOrDestination"] == "[RESTRICTED]"

        # Property B security cannot see or exit Property A gate entry
        assert len(c_sec_b.get("/api/v1/security/gate-logs/").data) == 0
        assert c_sec_b.post(f"/api/v1/security/gate-logs/{gate_id}/exit/", {}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert c_sec_b.post("/api/v1/security/gate-logs/", {
            "propertyId": str(self.prop_a.id), "visitorName": "Cross Prop",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        # Valid exit transitions inside -> exited; second exit fails cleanly
        exit_res = c_sec_a.post(f"/api/v1/security/gate-logs/{gate_id}/exit/", {}, format="json")
        assert exit_res.status_code == status.HTTP_200_OK
        assert exit_res.data["status"] == "exited"
        assert c_sec_a.post(f"/api/v1/security/gate-logs/{gate_id}/exit/", {}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # 2. Cloakroom Deposit & Release
        tkt_res = c_sec_a.post("/api/v1/cloakroom/tickets/", {
            "propertyId": str(self.prop_a.id),
            "ownerName": "Marcus Sterling",
            "roomNumber": "505",
            "contactPhone": "+13055551122",
            "itemCount": 2,
            "itemDescriptions": "2 Rimowa Suitcases",
            "storageRackLocation": "Rack B-4",
        }, format="json")
        assert tkt_res.status_code == status.HTTP_201_CREATED
        assert tkt_res.data["status"] == "stored"
        tkt_id = tkt_res.data["id"]

        # Shareholder gets masked guest PII on cloakroom tickets
        sh_tkt = c_sh.get("/api/v1/cloakroom/tickets/")
        assert sh_tkt.status_code == status.HTTP_200_OK
        assert sh_tkt.data[0]["ownerName"] == "M*** S***"
        assert sh_tkt.data[0]["contactPhone"] == "***1122"

        # Property B security isolated from Property A cloakroom ticket
        assert len(c_sec_b.get("/api/v1/cloakroom/tickets/").data) == 0
        assert c_sec_b.post(f"/api/v1/cloakroom/tickets/{tkt_id}/release/", {}, format="json").status_code == status.HTTP_404_NOT_FOUND

        # Release ticket -> stored -> released; duplicate release rejected
        rel_res = c_sec_a.post(f"/api/v1/cloakroom/tickets/{tkt_id}/release/", {}, format="json")
        assert rel_res.status_code == status.HTTP_200_OK
        assert rel_res.data["status"] == "released"
        assert c_sec_a.post(f"/api/v1/cloakroom/tickets/{tkt_id}/release/", {}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Operational events emitted with property scope
        assert OperationalEvent.objects.filter(organization=self.org, property=self.prop_a, channel="security").count() >= 4

        # WebSocket subscription authorization for transport_ and security_ channels
        async def _check_ws():
            cons = HMOSGatewayConsumer()
            cons.user = self.security_a
            cons.organization = self.org
            cons.allowed_properties = [str(self.prop_a.id)]
            assert await cons._authorize_subscription(f"security_{self.prop_a.id}") is True
            assert await cons._authorize_subscription(f"transport_{self.prop_a.id}") is True
            assert await cons._authorize_subscription(f"security_{self.prop_b.id}") is False
            assert await cons._authorize_subscription(f"transport_{self.prop_b.id}") is False

        asyncio.run(_check_ws())

    def test_cloakroom_sections_slots_lifecycle_and_isolation(self):
        c_sec_a = self._client(self.security_a)
        c_sec_b = self._client(self.security_b)
        c_hk = self._client(self.hk_a)
        c_sh = self._client(self.shareholder)

        # 1. Create a section with 3 auto-generated slots (A-01, A-02, A-03)
        sec_res = c_sec_a.post("/api/v1/cloakroom/sections/", {
            "propertyId": str(self.prop_a.id),
            "name": "Main Lobby Rack",
            "code": "A",
            "category": "general",
            "description": "Ground floor luggage rack",
            "slotCount": 3,
            "startNumber": 1,
        }, format="json")
        assert sec_res.status_code == status.HTTP_201_CREATED
        assert sec_res.data["code"] == "A"
        assert sec_res.data["category"] == "general"
        assert sec_res.data["totalSlots"] == 3
        assert sec_res.data["availableSlots"] == 3
        assert sec_res.data["occupiedSlots"] == 0
        assert [s["slotNumber"] for s in sec_res.data["slots"]] == ["A-01", "A-02", "A-03"]

        sec_id = sec_res.data["id"]
        slot_1 = sec_res.data["slots"][0]
        slot_2 = sec_res.data["slots"][1]
        slot_3 = sec_res.data["slots"][2]

        # Duplicate section code on same property is rejected
        dup_sec = c_sec_a.post("/api/v1/cloakroom/sections/", {
            "propertyId": str(self.prop_a.id),
            "name": "Duplicate Rack",
            "code": "a",
            "slotCount": 1,
        }, format="json")
        assert dup_sec.status_code == status.HTTP_400_BAD_REQUEST

        # Create an extra single slot and verify duplicate slot number prevention
        add_slot = c_sec_a.post("/api/v1/cloakroom/slots/", {
            "propertyId": str(self.prop_a.id),
            "sectionId": sec_id,
            "slotNumber": "A-04",
        }, format="json")
        assert add_slot.status_code == status.HTTP_201_CREATED
        assert add_slot.data["slotNumber"] == "A-04"
        assert add_slot.data["status"] == "available"
        slot_4_id = add_slot.data["id"]

        dup_slot = c_sec_a.post("/api/v1/cloakroom/slots/", {
            "propertyId": str(self.prop_a.id),
            "sectionId": sec_id,
            "slotNumber": "A-01",
        }, format="json")
        assert dup_slot.status_code == status.HTTP_400_BAD_REQUEST

        # 2. Maintenance status toggle (available <-> maintenance)
        maint_res = c_sec_a.patch(f"/api/v1/cloakroom/slots/{slot_3['id']}/", {
            "status": "maintenance",
            "notes": "Broken lock",
        }, format="json")
        assert maint_res.status_code == status.HTTP_200_OK
        assert maint_res.data["status"] == "maintenance"
        assert maint_res.data["notes"] == "Broken lock"

        # Cannot issue a ticket into a slot under maintenance
        bad_maint_tkt = c_sec_a.post("/api/v1/cloakroom/tickets/", {
            "propertyId": str(self.prop_a.id),
            "slotId": slot_3["id"],
            "ownerName": "Blocked Guest",
            "itemCount": 1,
            "itemDescriptions": "Duffel bag",
        }, format="json")
        assert bad_maint_tkt.status_code == status.HTTP_400_BAD_REQUEST

        # Restore slot_3 back to available
        avail_res = c_sec_a.patch(f"/api/v1/cloakroom/slots/{slot_3['id']}/", {
            "status": "available",
        }, format="json")
        assert avail_res.status_code == status.HTTP_200_OK
        assert avail_res.data["status"] == "available"

        # 3. Issue a ticket linked to slot_1 -> slot becomes 'occupied', rack location defaulted
        tkt_res = c_sec_a.post("/api/v1/cloakroom/tickets/", {
            "propertyId": str(self.prop_a.id),
            "slotId": slot_1["id"],
            "ownerName": "Sophia Sterling",
            "roomNumber": "404",
            "contactPhone": "+13055552233",
            "itemCount": 2,
            "itemDescriptions": "2 Leather Trunks",
        }, format="json")
        assert tkt_res.status_code == status.HTTP_201_CREATED
        assert tkt_res.data["slotId"] == slot_1["id"]
        assert tkt_res.data["storageRackLocation"] == "A-01 (Main Lobby Rack)"
        tkt_id = tkt_res.data["id"]

        # Section listing shows occupied counts and active ticket metadata
        list_res = c_sec_a.get(f"/api/v1/cloakroom/sections/?propertyId={self.prop_a.id}")
        assert list_res.status_code == status.HTTP_200_OK
        assert len(list_res.data) == 1
        sec_data = list_res.data[0]
        assert sec_data["totalSlots"] == 4
        assert sec_data["availableSlots"] == 3
        assert sec_data["occupiedSlots"] == 1
        occ_slot_data = next(s for s in sec_data["slots"] if s["id"] == slot_1["id"])
        assert occ_slot_data["status"] == "occupied"
        assert occ_slot_data["activeTicketId"] == tkt_id
        assert occ_slot_data["activeTicketNumber"] == tkt_res.data["ticketNumber"]
        assert occ_slot_data["activeGuestName"] == "Sophia Sterling"

        # Cannot issue another ticket into occupied slot_1
        double_book = c_sec_a.post("/api/v1/cloakroom/tickets/", {
            "propertyId": str(self.prop_a.id),
            "slotId": slot_1["id"],
            "ownerName": "Another Guest",
            "itemCount": 1,
            "itemDescriptions": "Briefcase",
        }, format="json")
        assert double_book.status_code == status.HTTP_400_BAD_REQUEST

        # Cannot patch status or delete occupied slot_1, nor delete section while slot is occupied
        assert c_sec_a.patch(f"/api/v1/cloakroom/slots/{slot_1['id']}/", {"status": "available"}, format="json").status_code == status.HTTP_400_BAD_REQUEST
        assert c_sec_a.delete(f"/api/v1/cloakroom/slots/{slot_1['id']}/").status_code == status.HTTP_400_BAD_REQUEST
        assert c_sec_a.delete(f"/api/v1/cloakroom/sections/{sec_id}/").status_code == status.HTTP_400_BAD_REQUEST

        # 4. RBAC & Cross-Property / Cross-Tenant Isolation
        assert c_hk.get("/api/v1/cloakroom/sections/").status_code == status.HTTP_403_FORBIDDEN
        assert c_sh.post("/api/v1/cloakroom/sections/", {
            "propertyId": str(self.prop_a.id), "name": "Blocked", "code": "X",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN
        sh_secs = c_sh.get(f"/api/v1/cloakroom/sections/?propertyId={self.prop_a.id}")
        assert sh_secs.status_code == status.HTTP_200_OK
        sh_occ = next(s for s in sh_secs.data[0]["slots"] if s["id"] == slot_1["id"])
        assert sh_occ["activeGuestName"] == "S*** S***"

        # Property B security staff cannot view, mutate, delete, or occupy Property A sections/slots
        assert len(c_sec_b.get("/api/v1/cloakroom/sections/").data) == 0
        assert c_sec_b.post("/api/v1/cloakroom/sections/", {
            "propertyId": str(self.prop_a.id), "name": "Cross", "code": "Z",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert c_sec_b.post("/api/v1/cloakroom/slots/", {
            "propertyId": str(self.prop_b.id), "sectionId": sec_id, "slotNumber": "B-01",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert c_sec_b.patch(f"/api/v1/cloakroom/slots/{slot_2['id']}/", {"status": "maintenance"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert c_sec_b.delete(f"/api/v1/cloakroom/slots/{slot_2['id']}/").status_code == status.HTTP_404_NOT_FOUND
        assert c_sec_b.delete(f"/api/v1/cloakroom/sections/{sec_id}/").status_code == status.HTTP_404_NOT_FOUND
        assert c_sec_b.post("/api/v1/cloakroom/tickets/", {
            "propertyId": str(self.prop_b.id), "slotId": slot_2["id"],
            "ownerName": "Cross Slot", "itemCount": 1, "itemDescriptions": "Bag",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        # Cross-tenant isolation
        other_org = Organization.objects.create(name="Other Org", code="OTHER", contact_email="o@other.example")
        other_prop = Property.objects.create(
            organization=other_org, name="Other Hotel", code="OTH-1",
            address="9 Other Rd", city="NY", country="US",
            contact_email="h@other.example", contact_phone="+12125550109",
        )
        other_sec = User.objects.create_user(
            email="sec@other.example", username="other_sec", password="Password123!",
            organization=other_org, role="SECURITY_STAFF",
        )
        other_sec.assigned_properties.add(other_prop)
        c_other = self._client(other_sec)
        assert len(c_other.get("/api/v1/cloakroom/sections/").data) == 0
        assert c_other.delete(f"/api/v1/cloakroom/sections/{sec_id}/").status_code == status.HTTP_404_NOT_FOUND

        # 5. Release ticket -> slot_1 returns to 'available', then slot and section can be deleted
        rel_res = c_sec_a.post(f"/api/v1/cloakroom/tickets/{tkt_id}/release/", {}, format="json")
        assert rel_res.status_code == status.HTTP_200_OK
        assert rel_res.data["status"] == "released"

        slot_1_obj = CloakroomSlot.objects.get(id=slot_1["id"])
        assert slot_1_obj.status == "available"

        assert c_sec_a.delete(f"/api/v1/cloakroom/slots/{slot_4_id}/").status_code == status.HTTP_200_OK
        assert not CloakroomSlot.objects.filter(id=slot_4_id).exists()

        assert c_sec_a.delete(f"/api/v1/cloakroom/sections/{sec_id}/").status_code == status.HTTP_200_OK
        assert not CloakroomSection.objects.filter(id=sec_id).exists()
        assert CloakroomSlot.objects.filter(section_id=sec_id).count() == 0

    def test_transport_trip_create_with_iso_pickup_time_and_nullable_fields(self):
        c_disp = self._client(self.dispatcher_a)

        res = c_disp.post("/api/v1/transport/trips/", {
            "propertyId": str(self.prop_a.id),
            "guestName": "Mridhul",
            "roomNumber": "102",
            "pickupLocation": "KKK",
            "dropoffLocation": "asdcsv",
            "pickupTime": "2026-12-14T12:37:00Z",
            "passengerCount": None,
            "flightNumber": None,
            "vendorName": None,
            "vehicleTypeRequested": "Mercedes-Benz S-Class (Sedan)",
            "fare": 120,
            "status": "scheduled",
        }, format="json")
        assert res.status_code == status.HTTP_201_CREATED
        assert res.data["guestName"] == "Mridhul"
        assert res.data["passengerCount"] == 1
        assert res.data["status"] == "requested"
        assert res.data["vehicleTypeRequested"] == "Mercedes-Benz S-Class (Sedan)"
        assert res.data["vehiclePlate"] == ""
        assert res.data["fare"] == 120.0
        assert res.data["pickupTime"].startswith("2026-12-14T12:37:00")

        # Invalid pickupTime or passengerCount returns clean 400 validation error, never 500
        bad_dt = c_disp.post("/api/v1/transport/trips/", {
            "propertyId": str(self.prop_a.id),
            "guestName": "Mridhul",
            "pickupTime": "not-a-datetime",
        }, format="json")
        assert bad_dt.status_code == status.HTTP_400_BAD_REQUEST

        bad_pax = c_disp.post("/api/v1/transport/trips/", {
            "propertyId": str(self.prop_a.id),
            "guestName": "Mridhul",
            "passengerCount": "abc",
        }, format="json")
        assert bad_pax.status_code == status.HTTP_400_BAD_REQUEST

    def test_transport_custom_vehicle_crud_direct_trip_assignment_and_isolation(self):
        c_disp = self._client(self.dispatcher_a)

        # 1. Create vehicles with custom categories (normalized)
        v1_res = c_disp.post("/api/v1/transport/vehicles/", {
            "propertyId": str(self.prop_a.id),
            "name": "Resort Buggy 1",
            "licensePlate": "EV-001",
            "category": "Electric Buggy",
            "capacity": 6,
            "make": "Club Car",
            "model": "Tempo 6",
            "vendorName": "Internal EV Fleet",
        }, format="json")
        assert v1_res.status_code == status.HTTP_201_CREATED
        assert v1_res.data["category"] == "electric_buggy"
        assert v1_res.data["make"] == "Club Car"
        assert v1_res.data["model"] == "Tempo 6"
        v1_id = v1_res.data["id"]

        v2_res = c_disp.post("/api/v1/transport/vehicles/", {
            "propertyId": str(self.prop_a.id),
            "name": "Heli Shuttle",
            "licensePlate": "HELI-01",
            "category": "helipad_shuttle",
            "capacity": 4,
        }, format="json")
        assert v2_res.status_code == status.HTTP_201_CREATED
        assert v2_res.data["category"] == "helipad_shuttle"
        v2_id = v2_res.data["id"]

        # 2. Update vehicle plate, category, make, model, name, capacity, status, vendorName
        upd_res = c_disp.patch(f"/api/v1/transport/vehicles/{v1_id}/", {
            "licensePlate": "EV-009",
            "category": "VIP Electric Buggy",
            "make": "EZ-GO",
            "model": "Express L6",
            "name": "VIP Buggy 9",
            "capacity": 8,
            "vendorName": "Apex EV Division",
        }, format="json")
        assert upd_res.status_code == status.HTTP_200_OK
        assert upd_res.data["licensePlate"] == "EV-009"
        assert upd_res.data["category"] == "vip_electric_buggy"
        assert upd_res.data["make"] == "EZ-GO"
        assert upd_res.data["model"] == "Express L6"
        assert upd_res.data["name"] == "VIP Buggy 9"
        assert upd_res.data["capacity"] == 8
        assert upd_res.data["vendorName"] == "Apex EV Division"

        # Duplicate licensePlate on update rejected cleanly
        dup_upd = c_disp.patch(f"/api/v1/transport/vehicles/{v1_id}/", {
            "licensePlate": "HELI-01",
        }, format="json")
        assert dup_upd.status_code == status.HTTP_400_BAD_REQUEST

        # 3. Direct vehicle assignment during trip creation
        trip_res = c_disp.post("/api/v1/transport/trips/", {
            "propertyId": str(self.prop_a.id),
            "guestName": "Ava Mercer",
            "pickupLocation": "Main Lobby",
            "dropoffLocation": "Private Marina",
            "vehicleId": v1_id,
            "fare": "75.00",
        }, format="json")
        assert trip_res.status_code == status.HTTP_201_CREATED
        assert trip_res.data["vehicleId"] == v1_id
        assert trip_res.data["vehicleName"] == "VIP Buggy 9"
        assert trip_res.data["vehiclePlate"] == "EV-009"
        assert trip_res.data["vendorName"] == "Apex EV Division"
        assert trip_res.data["status"] == "assigned"
        trip_id = trip_res.data["id"]

        # Non-active vehicle cannot be assigned during trip creation
        assert c_disp.patch(f"/api/v1/transport/vehicles/{v2_id}/", {"status": "maintenance"}, format="json").status_code == status.HTTP_200_OK
        bad_veh_trip = c_disp.post("/api/v1/transport/trips/", {
            "propertyId": str(self.prop_a.id),
            "guestName": "Blocked",
            "vehicleId": v2_id,
        }, format="json")
        assert bad_veh_trip.status_code == status.HTTP_400_BAD_REQUEST

        # 4. Delete unused vehicle succeeds (204), while deleting vehicle with active trip is blocked (400)
        assert c_disp.delete(f"/api/v1/transport/vehicles/{v2_id}/").status_code == status.HTTP_204_NO_CONTENT
        assert not TransportVehicle.objects.filter(id=v2_id).exists()

        assert c_disp.delete(f"/api/v1/transport/vehicles/{v1_id}/").status_code == status.HTTP_400_BAD_REQUEST

        # Once active trip completes, vehicle can be deleted
        assert c_disp.patch(f"/api/v1/transport/trips/{trip_id}/", {"status": "completed"}, format="json").status_code == status.HTTP_200_OK
        assert c_disp.delete(f"/api/v1/transport/vehicles/{v1_id}/").status_code == status.HTTP_204_NO_CONTENT
        assert not TransportVehicle.objects.filter(id=v1_id).exists()

        # 5. Cross-property & cross-tenant isolation
        v_a = c_disp.post("/api/v1/transport/vehicles/", {
            "propertyId": str(self.prop_a.id),
            "name": "Prop A Sedan",
            "licensePlate": "PROPA-1",
        }, format="json")
        assert v_a.status_code == status.HTTP_201_CREATED
        v_a_id = v_a.data["id"]

        disp_b = User.objects.create_user(
            email="disp_b@apextr.example", username="disp_b", password="Password123!",
            organization=self.org, role="TRANSPORT_DISPATCHER",
        )
        disp_b.assigned_properties.add(self.prop_b)
        c_disp_b = self._client(disp_b)
        assert c_disp_b.patch(f"/api/v1/transport/vehicles/{v_a_id}/", {"name": "Hijack"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert c_disp_b.delete(f"/api/v1/transport/vehicles/{v_a_id}/").status_code == status.HTTP_404_NOT_FOUND
        assert c_disp_b.post("/api/v1/transport/trips/", {
            "propertyId": str(self.prop_b.id),
            "guestName": "Cross Prop",
            "vehicleId": v_a_id,
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        other_org = Organization.objects.create(name="Transit Other", code="TROTH", contact_email="t@other.example")
        other_prop = Property.objects.create(
            organization=other_org, name="Other Resort", code="TRO-1",
            address="10 Other Way", city="NY", country="US",
            contact_email="p@other.example", contact_phone="+12125550111",
        )
        other_disp = User.objects.create_user(
            email="disp@other.example", username="other_disp", password="Password123!",
            organization=other_org, role="TRANSPORT_DISPATCHER",
        )
        other_disp.assigned_properties.add(other_prop)
        c_other = self._client(other_disp)
        assert c_other.patch(f"/api/v1/transport/vehicles/{v_a_id}/", {"name": "Cross Org"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert c_other.delete(f"/api/v1/transport/vehicles/{v_a_id}/").status_code == status.HTTP_404_NOT_FOUND
        assert c_other.post("/api/v1/transport/trips/", {
            "propertyId": str(other_prop.id),
            "guestName": "Cross Org",
            "vehicleId": v_a_id,
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST
