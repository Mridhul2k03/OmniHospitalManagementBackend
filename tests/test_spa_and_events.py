"""
Comprehensive Spa, Banquets & Event Management Integration Tests (Segment 10E):
- Spa services catalog, guest associations, therapist conflict prevention, status transitions
- Spa folio billing & duplicate billing prevention
- Banquet venues, availability/capacity checks, date validation, and conflict prevention
- Event status transitions, BEO breakdown GET, & BEO master folio POST billing
- Property isolation, PII masking for Shareholder, RBAC, & WebSocket channel auth
"""
import asyncio
from datetime import date, timedelta
from decimal import Decimal
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import ChargeEvent
from apps.billing.services import FolioService
from apps.guests.models import GuestProfile
from apps.operations.consumers import HMOSGatewayConsumer
from apps.operations.models import OperationalEvent
from apps.organizations.models import Organization
from apps.properties.models import Property
from apps.reservations.services import ReservationService
from apps.rooms.models import Room, RoomType


@pytest.mark.django_db
class TestSpaAndBanquetManagement:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Elysian Resort Holdings",
            code="ELYSIAN",
            contact_email="events@elysian.example",
        )
        self.prop_a = Property.objects.create(
            organization=self.org, name="Elysian Coast", code="ELY-A",
            address="1 Ocean Dr", city="San Diego", country="US",
            contact_email="a@elysian.example", contact_phone="+16195550101",
        )
        self.prop_b = Property.objects.create(
            organization=self.org, name="Elysian Valley", code="ELY-B",
            address="2 Valley Blvd", city="San Diego", country="US",
            contact_email="b@elysian.example", contact_phone="+16195550102",
        )

        self.rt_a = RoomType.objects.create(
            property=self.prop_a, name="Villa", code="VLA-A", base_price=Decimal("450.00")
        )
        self.room_505 = Room.objects.create(property=self.prop_a, room_type=self.rt_a, room_number="505")
        self.guest = GuestProfile.objects.create(
            organization=self.org, first_name="Clara", last_name="Bell", email="clara@guest.example"
        )
        res_a = ReservationService.create_reservation(
            organization=self.org, property_obj=self.prop_a, guest=self.guest,
            room_type_id=self.rt_a.id, check_in_date=date.today(), check_out_date=date.today() + timedelta(days=2),
            allocated_room=self.room_505, idempotency_key="seg10e-res-a",
        )
        self.folio_a = FolioService.get_or_create_folio(res_a)
        ChargeEvent.objects.filter(folio=self.folio_a).delete()
        self.folio_a.recalculate_balance()

        self.fd_a = User.objects.create_user(
            email="fd.a@elysian.example", username="ely_fd_a", password="Password123!",
            organization=self.org, role="FRONT_DESK",
        )
        self.fd_a.assigned_properties.add(self.prop_a)

        self.fd_b = User.objects.create_user(
            email="fd.b@elysian.example", username="ely_fd_b", password="Password123!",
            organization=self.org, role="FRONT_DESK",
        )
        self.fd_b.assigned_properties.add(self.prop_b)

        self.hk_a = User.objects.create_user(
            email="hk.a@elysian.example", username="ely_hk_a", password="Password123!",
            organization=self.org, role="HOUSEKEEPING",
        )
        self.hk_a.assigned_properties.add(self.prop_a)

        self.shareholder = User.objects.create_user(
            email="sh@elysian.example", username="ely_sh", password="Password123!",
            organization=self.org, role="SHAREHOLDER",
        )

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_spa_service_therapist_conflict_transitions_and_folio_billing(self):
        c_fd = self._client(self.fd_a)

        # Create Spa service catalog entry
        svc_res = c_fd.post("/api/v1/spa/services/", {
            "propertyId": str(self.prop_a.id),
            "category": "Massage",
            "name": "Hot Stone Therapy",
            "durationMinutes": 60,
            "price": "160.00",
        }, format="json")
        assert svc_res.status_code == status.HTTP_201_CREATED
        svc_id = svc_res.data["id"]

        # Book appointment linked to service & guest
        apt_res = c_fd.post("/api/v1/spa/appointments/", {
            "propertyId": str(self.prop_a.id),
            "serviceId": svc_id,
            "guestId": str(self.guest.id),
            "roomNumber": "505",
            "therapistName": "Aria",
            "scheduledDateTime": "2026-12-20T14:00:00Z",
        }, format="json")
        assert apt_res.status_code == status.HTTP_201_CREATED
        assert apt_res.data["guestId"] == str(self.guest.id)
        assert apt_res.data["amount"] == 160.0
        apt_id = apt_res.data["id"]

        # Overlapping booking for SAME therapist is rejected (400)
        conflict = c_fd.post("/api/v1/spa/appointments/", {
            "propertyId": str(self.prop_a.id),
            "serviceId": svc_id,
            "therapistName": "Aria",
            "scheduledDateTime": "2026-12-20T14:30:00Z",
        }, format="json")
        assert conflict.status_code == status.HTTP_400_BAD_REQUEST

        # Adjacent non-overlapping slot succeeds (15:00Z)
        ok_next = c_fd.post("/api/v1/spa/appointments/", {
            "propertyId": str(self.prop_a.id),
            "serviceId": svc_id,
            "therapistName": "Aria",
            "scheduledDateTime": "2026-12-20T15:00:00Z",
        }, format="json")
        assert ok_next.status_code == status.HTTP_201_CREATED

        # Status transitions: booked -> in_progress -> completed; completed -> booked rejected
        assert c_fd.patch(f"/api/v1/spa/appointments/{apt_id}/", {"status": "in_progress"}, format="json").status_code == status.HTTP_200_OK
        assert c_fd.patch(f"/api/v1/spa/appointments/{apt_id}/", {"status": "completed"}, format="json").status_code == status.HTTP_200_OK
        assert c_fd.patch(f"/api/v1/spa/appointments/{apt_id}/", {"status": "booked"}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Post completed spa appointment to guest folio; duplicate key guarded
        bill_res = c_fd.post(f"/api/v1/spa/appointments/{apt_id}/folio/", {
            "roomNumber": "505",
            "idempotencyKey": "spa-bill-1",
        }, format="json")
        assert bill_res.status_code == status.HTTP_200_OK
        assert bill_res.data["totalCharged"] == 160.0
        self.folio_a.refresh_from_db()
        assert self.folio_a.total_charges == Decimal("160.00")

        assert c_fd.post(f"/api/v1/spa/appointments/{apt_id}/folio/", {
            "roomNumber": "505",
            "idempotencyKey": "spa-bill-second",
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST
        replay = c_fd.post(f"/api/v1/spa/appointments/{apt_id}/folio/", {
            "roomNumber": "505",
            "idempotencyKey": "spa-bill-1",
        }, format="json")
        assert replay.status_code == status.HTTP_200_OK
        assert replay.data.get("idempotent") is True

    def test_banquets_capacity_dates_conflict_beo_folio_and_isolation(self):
        c_fd_a = self._client(self.fd_a)
        c_fd_b = self._client(self.fd_b)
        c_hk = self._client(self.hk_a)
        c_sh = self._client(self.shareholder)

        # Create Grand Ballroom venue in Property A
        v_res = c_fd_a.post("/api/v1/events/venues/", {
            "propertyId": str(self.prop_a.id),
            "name": "Pacific Ballroom",
            "capacityCocktail": 150,
            "capacityBanquet": 100,
            "capacityTheatre": 180,
            "hourlyRate": "800.00",
        }, format="json")
        assert v_res.status_code == status.HTTP_201_CREATED
        venue_id = v_res.data["id"]

        # Invalid endDate <= startDate rejected (400)
        assert c_fd_a.post("/api/v1/events/", {
            "propertyId": str(self.prop_a.id),
            "venueId": venue_id,
            "title": "Bad Dates Gala",
            "startDate": "2026-12-25T17:00:00Z",
            "endDate": "2026-12-25T09:00:00Z",
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Over-capacity booking rejected (130 > capacityBanquet 100)
        assert c_fd_a.post("/api/v1/events/", {
            "propertyId": str(self.prop_a.id),
            "venueId": venue_id,
            "title": "Oversized Banquet",
            "startDate": "2026-12-25T09:00:00Z",
            "endDate": "2026-12-25T17:00:00Z",
            "attendeeCount": 130,
            "setupStyle": "banquet",
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Valid confirmed banquet event
        ev_res = c_fd_a.post("/api/v1/events/", {
            "propertyId": str(self.prop_a.id),
            "venueId": venue_id,
            "title": "Winter Tech Summit",
            "clientName": "Horizon Capital",
            "clientContact": "+16195554321",
            "startDate": "2026-12-25T09:00:00Z",
            "endDate": "2026-12-25T17:00:00Z",
            "attendeeCount": 80,
            "setupStyle": "banquet",
            "status": "confirmed",
            "totalRevenue": "10000.00",
        }, format="json")
        assert ev_res.status_code == status.HTTP_201_CREATED
        ev_id = ev_res.data["id"]

        # Venue availability endpoint reflects conflict & overlapping confirmed booking fails
        avail = c_fd_a.get(
            f"/api/v1/events/venues/{venue_id}/availability/?startDate=2026-12-25T12:00:00Z&endDate=2026-12-25T15:00:00Z"
        )
        assert avail.status_code == status.HTTP_200_OK
        assert avail.data["available"] is False

        overlap_confirmed = c_fd_a.post("/api/v1/events/", {
            "propertyId": str(self.prop_a.id),
            "venueId": venue_id,
            "title": "Conflicting Event",
            "startDate": "2026-12-25T12:00:00Z",
            "endDate": "2026-12-25T15:00:00Z",
            "attendeeCount": 40,
            "status": "confirmed",
        }, format="json")
        assert overlap_confirmed.status_code == status.HTTP_400_BAD_REQUEST

        # BEO GET breakdown preserved; POST posts charge to master folio with duplicate protection
        beo_get = c_fd_a.get(f"/api/v1/events/{ev_id}/folio/")
        assert beo_get.status_code == status.HTTP_200_OK
        assert beo_get.data["total"] == 10000.0

        beo_post = c_fd_a.post(f"/api/v1/events/{ev_id}/folio/", {
            "roomNumber": "505",
            "idempotencyKey": "beo-post-1",
        }, format="json")
        assert beo_post.status_code == status.HTTP_200_OK
        assert beo_post.data["totalCharged"] == 10000.0
        assert c_fd_a.post(f"/api/v1/events/{ev_id}/folio/", {
            "roomNumber": "505",
            "idempotencyKey": "beo-post-dup",
        }, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Event status transition lifecycle
        assert c_fd_a.patch(f"/api/v1/events/{ev_id}/", {"status": "in_progress"}, format="json").status_code == status.HTTP_200_OK
        assert c_fd_a.patch(f"/api/v1/events/{ev_id}/", {"status": "completed"}, format="json").status_code == status.HTTP_200_OK
        assert c_fd_a.patch(f"/api/v1/events/{ev_id}/", {"status": "confirmed"}, format="json").status_code == status.HTTP_400_BAD_REQUEST

        # Property isolation & RBAC + Shareholder PII masking
        assert len(c_fd_b.get("/api/v1/events/").data) == 0
        assert len(c_fd_b.get("/api/v1/events/venues/").data) == 0
        assert c_fd_b.post("/api/v1/events/", {
            "propertyId": str(self.prop_b.id),
            "venueId": venue_id,
            "title": "Cross Prop Hijack",
            "startDate": "2026-12-28T09:00:00Z",
            "endDate": "2026-12-28T12:00:00Z",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

        assert c_hk.get("/api/v1/spa/services/").status_code == status.HTTP_403_FORBIDDEN
        assert c_hk.get("/api/v1/events/").status_code == status.HTTP_403_FORBIDDEN

        sh_ev = c_sh.get("/api/v1/events/")
        assert sh_ev.status_code == status.HTTP_200_OK
        assert sh_ev.data[0]["clientName"] == "H*** C***"
        assert sh_ev.data[0]["clientContact"] == "***4321"

        assert OperationalEvent.objects.filter(organization=self.org, property=self.prop_a, channel="events").exists()

        # WebSocket subscription authorization for spa_ and events_
        async def _check_ws():
            cons = HMOSGatewayConsumer()
            cons.user = self.fd_a
            cons.organization = self.org
            cons.allowed_properties = [str(self.prop_a.id)]
            assert await cons._authorize_subscription(f"spa_{self.prop_a.id}") is True
            assert await cons._authorize_subscription(f"events_{self.prop_a.id}") is True
            assert await cons._authorize_subscription(f"spa_{self.prop_b.id}") is False
            assert await cons._authorize_subscription(f"events_{self.prop_b.id}") is False

        asyncio.run(_check_ws())
