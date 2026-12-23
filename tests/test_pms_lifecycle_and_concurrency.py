"""
Comprehensive PMS Integration & Concurrency Tests (Segment 08):
- Full Guest Lifecycle: Availability (read-only) -> Reservation -> Check-in -> Folio Charge ->
  Payment Settlement -> Check-out -> Auto Housekeeping Task -> Housekeeping Ready -> Room AVAILABLE
- Reservation Modification (date/room_type swap releases & re-locks inventory atomically)
- Group Bookings (`room_count=2`) & Idempotency & Cancellation release
- Physical Room double-booking & invalid room/reservation transition guards
- Multi-threaded concurrent double-booking race prevention
- Guest identity document masking for non-front-desk roles
"""
import pytest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from django.db import close_old_connections
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.availability.models import RoomAvailability
from apps.billing.models import Folio
from apps.guests.models import GuestProfile
from apps.operations.models import HousekeepingTask
from apps.organizations.models import Organization
from apps.properties.models import Property
from apps.reservations.models import Reservation
from apps.reservations.services import ReservationService
from apps.rooms.models import Room, RoomType


@pytest.mark.django_db
class TestPMSIntegrationLifecycle:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Summit Hospitality", code="SUMMIT", contact_email="ops@summit.example"
        )
        self.prop = Property.objects.create(
            organization=self.org, name="Summit Peak Hotel", code="SUM-1",
            address="1 Alpine Way", city="Denver", state="CO", country="US", postal_code="80202",
            contact_email="front@summit.example", contact_phone="+13035550101",
        )
        self.rt_std = RoomType.objects.create(
            property=self.prop, name="Alpine Standard", code="ALP-STD",
            base_occupancy=2, max_occupancy=2, base_price=Decimal("200.00"),
        )
        self.rt_suite = RoomType.objects.create(
            property=self.prop, name="Alpine Suite", code="ALP-STE",
            base_occupancy=2, max_occupancy=4, base_price=Decimal("400.00"),
        )
        self.room_1 = Room.objects.create(property=self.prop, room_type=self.rt_std, room_number="101")
        self.room_2 = Room.objects.create(property=self.prop, room_type=self.rt_std, room_number="102")
        self.suite_1 = Room.objects.create(property=self.prop, room_type=self.rt_suite, room_number="201")

        self.front_desk = User.objects.create_user(
            email="fd@summit.example", username="summit_fd", password="Password123!",
            organization=self.org, role="FRONT_DESK",
        )
        self.hk_staff = User.objects.create_user(
            email="hk@summit.example", username="summit_hk", password="Password123!",
            organization=self.org, role="HOUSEKEEPING",
        )
        self.accountant = User.objects.create_user(
            email="acct@summit.example", username="summit_acct", password="Password123!",
            organization=self.org, role="ACCOUNTANT",
        )

        self.guest = GuestProfile.objects.create(
            organization=self.org, first_name="Clara", last_name="Alpine",
            email="clara@guest.example", phone_number="+13035550999",
            id_document_type="PASSPORT", id_document_number="US98765432",
        )

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_full_end_to_end_guest_and_housekeeping_lifecycle(self):
        c_fd = self._client(self.front_desk)
        c_hk = self._client(self.hk_staff)

        today = date.today()
        d_in = today + timedelta(days=2)
        d_out = today + timedelta(days=4)

        # 1. Read-only GET availability search must NOT create RoomAvailability rows when missing
        RoomAvailability.objects.filter(property=self.prop).delete()
        avail_res = APIClient().get("/api/v1/availability/search/", {
            "property_id": str(self.prop.id),
            "check_in": d_in.strftime("%Y-%m-%d"),
            "check_out": d_out.strftime("%Y-%m-%d"),
            "adults": 2,
        })
        assert avail_res.status_code == status.HTTP_200_OK
        assert RoomAvailability.objects.filter(property=self.prop).count() == 0

        # 2. Create Reservation (locks inventory atomically)
        res_resp = c_fd.post("/api/v1/reservations/", {
            "property_id": str(self.prop.id),
            "guest_id": str(self.guest.id),
            "room_type_id": str(self.rt_std.id),
            "room_id": str(self.room_1.id),
            "check_in_date": d_in.strftime("%Y-%m-%d"),
            "check_out_date": d_out.strftime("%Y-%m-%d"),
            "total_adults": 2,
            "idempotency_key": "e2e-lifecycle-001",
        }, format="json")
        assert res_resp.status_code == status.HTTP_201_CREATED
        res_id = res_resp.data["reservation"]["id"]
        assert RoomAvailability.objects.get(property=self.prop, room_type=self.rt_std, date=d_in).available_rooms == 1

        # Overlapping booking allocating the SAME physical room_1 is rejected cleanly
        conflict_resp = c_fd.post("/api/v1/reservations/", {
            "property_id": str(self.prop.id),
            "guest_id": str(self.guest.id),
            "room_type_id": str(self.rt_std.id),
            "room_id": str(self.room_1.id),
            "check_in_date": d_in.strftime("%Y-%m-%d"),
            "check_out_date": d_out.strftime("%Y-%m-%d"),
            "idempotency_key": "e2e-lifecycle-002",
        }, format="json")
        assert conflict_resp.status_code == status.HTTP_400_BAD_REQUEST

        # 3. Check-In -> Room 101 becomes OCCUPIED, Reservation -> IN_HOUSE, Folio -> OPEN ($400)
        ci_resp = c_fd.post("/api/v1/frontoffice/check-in/", {
            "reservation_id": res_id,
            "room_id": str(self.room_1.id),
            "is_id_verified": True,
        }, format="json")
        assert ci_resp.status_code == status.HTTP_200_OK
        self.room_1.refresh_from_db()
        assert self.room_1.status == "OCCUPIED"

        # Invalid manual jump OCCUPIED -> AVAILABLE bypassed check-out is blocked (400)
        bad_trans = c_fd.post(f"/api/v1/rooms/{self.room_1.id}/status-transition/", {"status": "AVAILABLE"}, format="json")
        assert bad_trans.status_code == status.HTTP_400_BAD_REQUEST

        # 4. Folio Charge + Payment Settlement + Check-Out
        folio = Folio.objects.get(reservation_id=res_id)
        pay_resp = c_fd.post("/api/v1/payments/", {
            "folio_id": str(folio.id),
            "amount": "400.00",
            "payment_method": "CREDIT_CARD",
            "gateway": "STRIPE",
            "idempotency_key": "e2e-pay-001",
        }, format="json")
        assert pay_resp.status_code == status.HTTP_201_CREATED
        assert pay_resp.data["folio_balance"] == 0.0

        co_resp = c_fd.post("/api/v1/frontoffice/check-out/", {"reservation_id": res_id}, format="json")
        assert co_resp.status_code == status.HTTP_200_OK
        self.room_1.refresh_from_db()
        assert self.room_1.status == "DIRTY"

        # 5. Checkout automatically dispatched a 'dirty' HousekeepingTask -> complete turnover -> Room AVAILABLE
        hk_task = HousekeepingTask.objects.filter(room=self.room_1, status="dirty").first()
        assert hk_task is not None
        assert c_hk.patch(f"/api/v1/housekeeping/tasks/{hk_task.id}/", {"status": "cleaning_started"}, format="json").status_code == 200
        self.room_1.refresh_from_db()
        assert self.room_1.status == "CLEANING"

        assert c_hk.patch(f"/api/v1/housekeeping/tasks/{hk_task.id}/", {"status": "ready"}, format="json").status_code == 200
        self.room_1.refresh_from_db()
        assert self.room_1.status == "AVAILABLE"

    def test_reservation_modification_and_group_booking_inventory_sync(self):
        c_fd = self._client(self.front_desk)
        today = date.today()
        d1 = today + timedelta(days=5)
        d2 = today + timedelta(days=7)
        d3 = today + timedelta(days=9)

        # Group booking of 2 Standard rooms for [d1..d2)
        grp_resp = c_fd.post("/api/v1/reservations/", {
            "property_id": str(self.prop.id),
            "guest_id": str(self.guest.id),
            "room_type_id": str(self.rt_std.id),
            "check_in_date": d1.strftime("%Y-%m-%d"),
            "check_out_date": d2.strftime("%Y-%m-%d"),
            "room_count": 2,
        }, format="json")
        assert grp_resp.status_code == status.HTTP_201_CREATED
        res_id = grp_resp.data["reservation"]["id"]
        assert len(grp_resp.data["reservation"]["reservation_rooms"]) == 2
        assert Decimal(grp_resp.data["reservation"]["total_amount"]) == Decimal("800.00")
        assert RoomAvailability.objects.get(property=self.prop, room_type=self.rt_std, date=d1).available_rooms == 0

        # Modify to 1-night dates [d2..d3) & Suite category -> fails because room_count=2 but only 1 suite exists!
        fail_mod = c_fd.patch(f"/api/v1/reservations/{res_id}/", {
            "check_in_date": d2.strftime("%Y-%m-%d"),
            "check_out_date": d3.strftime("%Y-%m-%d"),
            "room_type_id": str(self.rt_suite.id),
        }, format="json")
        assert fail_mod.status_code == status.HTTP_400_BAD_REQUEST
        # Atomic rollback preserved original [d1..d2) Standard locks!
        assert RoomAvailability.objects.get(property=self.prop, room_type=self.rt_std, date=d1).available_rooms == 0

        # Valid date shift to [d2..d3) on same Standard type releases [d1..d2) and locks [d2..d3)
        ok_mod = c_fd.patch(f"/api/v1/reservations/{res_id}/", {
            "check_in_date": d2.strftime("%Y-%m-%d"),
            "check_out_date": d3.strftime("%Y-%m-%d"),
        }, format="json")
        assert ok_mod.status_code == status.HTTP_200_OK
        assert RoomAvailability.objects.get(property=self.prop, room_type=self.rt_std, date=d1).available_rooms == 2
        assert RoomAvailability.objects.get(property=self.prop, room_type=self.rt_std, date=d2).available_rooms == 0

        # Cancel group reservation releases both rooms on [d2..d3)
        assert c_fd.post(f"/api/v1/reservations/{res_id}/cancel/", {}, format="json").status_code == 200
        assert RoomAvailability.objects.get(property=self.prop, room_type=self.rt_std, date=d2).available_rooms == 2

    def test_guest_id_document_protection_masks_non_frontdesk_roles(self):
        # Accountant has read access to guests but must see masked ID document number
        acct_res = self._client(self.accountant).get(f"/api/v1/guests/{self.guest.id}/")
        assert acct_res.status_code == status.HTTP_200_OK
        assert acct_res.data["id_document_number"] == "******5432"
        assert acct_res.data["masked_id_document"] == "******5432"

        # Front desk receives unmasked ID document for verification + masked_id_document alias
        fd_res = self._client(self.front_desk).get(f"/api/v1/guests/{self.guest.id}/")
        assert fd_res.status_code == status.HTTP_200_OK
        assert fd_res.data["id_document_number"] == "US98765432"
        assert fd_res.data["masked_id_document"] == "******5432"

    def test_reservation_check_in_out_times_and_full_modify_lifecycle(self):
        c_fd = self._client(self.front_desk)
        today = date.today()
        d1 = today + timedelta(days=20)
        d2 = today + timedelta(days=22)

        # 1. Omitted times default to property check_in_time / check_out_time
        def_resp = c_fd.post("/api/v1/reservations/", {
            "property_id": str(self.prop.id),
            "guest_id": str(self.guest.id),
            "room_type_id": str(self.rt_std.id),
            "room_id": str(self.room_1.id),
            "check_in_date": d1.strftime("%Y-%m-%d"),
            "check_out_date": d2.strftime("%Y-%m-%d"),
        }, format="json")
        assert def_resp.status_code == status.HTTP_201_CREATED
        assert def_resp.data["reservation"]["check_in_time"] == "14:00:00"
        assert def_resp.data["reservation"]["check_out_time"] == "11:00:00"
        r1_id = def_resp.data["reservation"]["id"]

        # 2. Explicit camelCase checkInTime / checkOutTime persisted cleanly
        d3 = today + timedelta(days=25)
        d4 = today + timedelta(days=27)
        cam_resp = c_fd.post("/api/v1/reservations/", {
            "property_id": str(self.prop.id),
            "guest_id": str(self.guest.id),
            "room_type_id": str(self.rt_std.id),
            "checkInDate": d3.strftime("%Y-%m-%d"),
            "checkOutDate": d4.strftime("%Y-%m-%d"),
            "checkInTime": "15:30:00",
            "checkOutTime": "12:15:00",
        }, format="json")
        assert cam_resp.status_code == status.HTTP_201_CREATED
        assert cam_resp.data["reservation"]["check_in_time"] == "15:30:00"
        assert cam_resp.data["reservation"]["check_out_time"] == "12:15:00"
        r2_id = cam_resp.data["reservation"]["id"]

        # 3. Full modify (POST /modify/) updating times, category + physical unit room_id, guests, channel='ota', special_requests
        mod_resp = c_fd.post(f"/api/v1/reservations/{r2_id}/modify/", {
            "check_in_time": "16:00:00",
            "check_out_time": "10:30:00",
            "room_type_id": str(self.rt_suite.id),
            "room_id": str(self.suite_1.id),
            "total_adults": 3,
            "total_children": 1,
            "channel": "ota",
            "special_requests": "High floor suite with early breakfast",
        }, format="json")
        assert mod_resp.status_code == status.HTTP_200_OK
        r2_data = mod_resp.data["reservation"]
        assert r2_data["check_in_time"] == "16:00:00"
        assert r2_data["check_out_time"] == "10:30:00"
        assert r2_data["total_adults"] == 3
        assert r2_data["total_children"] == 1
        assert r2_data["source"] == "OTA_BOOKING_COM"
        assert r2_data["special_requests"] == "High floor suite with early breakfast"
        assert Decimal(r2_data["total_amount"]) == Decimal("800.00")
        assert r2_data["reservation_rooms"][0]["room_type"] == self.rt_suite.id
        assert r2_data["reservation_rooms"][0]["allocated_room"] == self.suite_1.id

        # 4. Omitting room_id / times via PATCH leaves allocated_room and times intact
        patch_meta = c_fd.patch(f"/api/v1/reservations/{r2_id}/", {
            "source": "CORPORATE",
        }, format="json")
        assert patch_meta.status_code == status.HTTP_200_OK
        assert patch_meta.data["reservation"]["source"] == "CORPORATE"
        assert patch_meta.data["reservation"]["check_in_time"] == "16:00:00"
        assert patch_meta.data["reservation"]["reservation_rooms"][0]["allocated_room"] == self.suite_1.id

        # 5. Explicit room_id=null unassigns physical room cleanly
        unassign_resp = c_fd.patch(f"/api/v1/reservations/{r2_id}/", {"room_id": None}, format="json")
        assert unassign_resp.status_code == status.HTTP_200_OK
        assert unassign_resp.data["reservation"]["reservation_rooms"][0]["allocated_room"] is None

        # 6. Physical room conflict on overlapping reservation rejected cleanly (400)
        c_fd.post("/api/v1/reservations/", {
            "property_id": str(self.prop.id),
            "guest_id": str(self.guest.id),
            "room_type_id": str(self.rt_std.id),
            "room_id": str(self.room_2.id),
            "check_in_date": d1.strftime("%Y-%m-%d"),
            "check_out_date": d2.strftime("%Y-%m-%d"),
        }, format="json")
        conflict_mod = c_fd.patch(f"/api/v1/reservations/{r1_id}/", {
            "room_id": str(self.room_2.id),
        }, format="json")
        assert conflict_mod.status_code == status.HTTP_400_BAD_REQUEST

        # 7. Cross-property room_id assignment blocked (403) and restricted staff isolated from sibling property reservations (404)
        prop_b = Property.objects.create(
            organization=self.org, name="Summit Valley Lodge", code="SUM-2",
            address="2 Valley Rd", city="Aspen", state="CO", country="US", postal_code="81611",
            contact_email="valley@summit.example", contact_phone="+13035550202",
        )
        rt_b = RoomType.objects.create(
            property=prop_b, name="Valley King", code="VAL-KNG",
            base_occupancy=2, max_occupancy=2, base_price=Decimal("250.00"),
        )
        room_b = Room.objects.create(property=prop_b, room_type=rt_b, room_number="301")

        cross_room_resp = c_fd.patch(f"/api/v1/reservations/{r1_id}/", {
            "room_id": str(room_b.id),
        }, format="json")
        assert cross_room_resp.status_code == status.HTTP_403_FORBIDDEN

        fd_prop_b = User.objects.create_user(
            email="fd_b@summit.example", username="summit_fdb", password="Password123!",
            organization=self.org, role="FRONT_DESK",
        )
        fd_prop_b.assigned_properties.add(prop_b)
        c_fd_b = self._client(fd_prop_b)
        assert c_fd_b.patch(f"/api/v1/reservations/{r1_id}/", {"total_adults": 2}, format="json").status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db(transaction=True)
class TestReservationConcurrencySafety:
    def test_concurrent_bookings_prevent_double_booking_and_negative_inventory(self):
        org = Organization.objects.create(
            name="Concurrent Hotels", code="CONC", contact_email="ops@conc.example"
        )
        prop = Property.objects.create(
            organization=org, name="Conc Plaza", code="CNC-1",
            address="1 Race St", city="NY", state="NY", country="US", postal_code="10001",
            contact_email="front@conc.example", contact_phone="+12125550101",
        )
        rt = RoomType.objects.create(
            property=prop, name="Single King", code="SK-1",
            base_occupancy=1, max_occupancy=2, base_price=Decimal("300.00"),
        )
        # Strictly 1 physical room available!
        Room.objects.create(property=prop, room_type=rt, room_number="501")
        guest = GuestProfile.objects.create(
            organization=org, first_name="Race", last_name="Tester",
            email="race@guest.example", phone_number="+12125550199",
        )

        check_in = date.today() + timedelta(days=15)
        check_out = check_in + timedelta(days=2)
        RoomAvailability.objects.create(
            property=prop, room_type=rt, date=check_in, total_rooms=1, available_rooms=1, locked_rooms=0
        )
        RoomAvailability.objects.create(
            property=prop, room_type=rt, date=check_in + timedelta(days=1), total_rooms=1, available_rooms=1, locked_rooms=0
        )

        import time
        from django.db import OperationalError

        def attempt_booking(idx):
            for _ in range(8):
                close_old_connections()
                try:
                    res = ReservationService.create_reservation(
                        organization=org,
                        property_obj=prop,
                        guest=guest,
                        room_type_id=rt.id,
                        check_in_date=check_in,
                        check_out_date=check_out,
                        idempotency_key=f"conc-{idx}",
                    )
                    return ("ok", str(res.id))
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
            results = list(pool.map(attempt_booking, range(4)))

        successes = [r for r in results if r[0] == "ok"]
        failures = [r for r in results if r[0] == "err"]
        assert len(successes) == 1
        assert len(failures) == 3

        avail_rec = RoomAvailability.objects.get(property=prop, room_type=rt, date=check_in)
        assert avail_rec.available_rooms == 0
        assert avail_rec.locked_rooms == 1
        assert Reservation.objects.filter(property=prop, status="CONFIRMED").count() == 1
