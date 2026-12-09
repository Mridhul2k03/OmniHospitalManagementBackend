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
from apps.operations.models import OperationalEvent, TransportTrip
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
