from datetime import date, timedelta
import pytest
from rest_framework.test import APIClient
from rest_framework import status
from apps.organizations.models import Organization
from apps.accounts.models import User
from apps.properties.models import Property
from apps.rooms.models import RoomType, Room
from apps.guests.models import GuestProfile
from apps.availability.models import RoomAvailability
from apps.availability.services import AvailabilityService
from apps.reservations.models import Reservation
from apps.reservations.services import ReservationService


@pytest.mark.django_db
class TestReservationAndAvailabilityEngine:
    def setup_method(self):
        self.client = APIClient()

        self.org = Organization.objects.create(name="Apex Hospitality", code="apex-hosp", contact_email="contact@apex.com")
        self.staff_user = User.objects.create_user(
            email="desk@apex.com",
            username="apex_desk",
            password="Password123!",
            organization=self.org,
            role="FRONT_DESK"
        )
        self.property = Property.objects.create(
            organization=self.org,
            name="Apex Grand Hotel",
            code="APEX-MAIN",
            address="789 Central Ave",
            city="Chicago",
            state="IL",
            postal_code="60601",
            contact_email="frontdesk@apex.com",
            contact_phone="5551234567"
        )
        self.room_type = RoomType.objects.create(
            property=self.property,
            name="Deluxe King",
            code="DLX-KNG",
            base_occupancy=2,
            max_occupancy=3,
            base_price=250.00
        )
        # Create 2 physical rooms
        self.room_101 = Room.objects.create(
            property=self.property,
            room_type=self.room_type,
            room_number="101"
        )
        self.room_102 = Room.objects.create(
            property=self.property,
            room_type=self.room_type,
            room_number="102"
        )

        self.guest = GuestProfile.objects.create(
            organization=self.org,
            first_name="Eleanor",
            last_name="Vance",
            email="eleanor@example.com",
            phone_number="5559876543"
        )

        self.client.force_authenticate(user=self.staff_user)

        # Pre-populate availability records for a date range (for test purposes)
        # In production, this would be done by a management command or during reservation creation
        from datetime import date, timedelta
        today = date.today()
        for d in range(0, 30):  # 30 days ahead
            check_date = today + timedelta(days=d)
            RoomAvailability.objects.get_or_create(
                property=self.property,
                room_type=self.room_type,
                date=check_date,
                defaults={
                    'total_rooms': 2,
                    'available_rooms': 2,
                    'locked_rooms': 0,
                }
            )

    def test_availability_search(self):
        today = date.today()
        check_in = today + timedelta(days=5)
        check_out = today + timedelta(days=7)

        response = self.client.get('/api/v1/availability/search/', {
            'property_id': str(self.property.id),
            'check_in': check_in.strftime('%Y-%m-%d'),
            'check_out': check_out.strftime('%Y-%m-%d'),
            'adults': 2
        })

        assert response.status_code == status.HTTP_200_OK
        assert response.data['success'] is True
        assert len(response.data['available_room_types']) == 1
        rt_data = response.data['available_room_types'][0]
        assert rt_data['room_type_id'] == str(self.room_type.id)
        assert rt_data['total_nights'] == 2
        assert rt_data['estimated_total'] == 500.00

    def test_successful_reservation_locks_inventory(self):
        today = date.today()
        check_in = today + timedelta(days=10)
        check_out = today + timedelta(days=12)

        payload = {
            'property_id': str(self.property.id),
            'guest_id': str(self.guest.id),
            'room_type_id': str(self.room_type.id),
            'check_in_date': check_in.strftime('%Y-%m-%d'),
            'check_out_date': check_out.strftime('%Y-%m-%d'),
            'total_adults': 2,
            'source': 'DIRECT',
            'idempotency_key': 'test-unique-key-001'
        }

        response = self.client.post('/api/v1/reservations/', payload, format='json')
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['success'] is True
        res_data = response.data['reservation']
        assert res_data['status'] == 'CONFIRMED'
        assert res_data['total_amount'] == '500.00'
        assert 'confirmation_code' in res_data

        # Verify inventory has been decremented
        avail_record = RoomAvailability.objects.get(
            property=self.property,
            room_type=self.room_type,
            date=check_in
        )
        assert avail_record.available_rooms == 1
        assert avail_record.locked_rooms == 1

    def test_idempotency_key_prevents_duplicate_booking(self):
        today = date.today()
        check_in = today + timedelta(days=15)
        check_out = today + timedelta(days=17)

        payload = {
            'property_id': str(self.property.id),
            'guest_id': str(self.guest.id),
            'room_type_id': str(self.room_type.id),
            'check_in_date': check_in.strftime('%Y-%m-%d'),
            'check_out_date': check_out.strftime('%Y-%m-%d'),
            'total_adults': 1,
            'idempotency_key': 'idem-duplicate-prevent-key'
        }

        resp1 = self.client.post('/api/v1/reservations/', payload, format='json')
        assert resp1.status_code == status.HTTP_201_CREATED
        code1 = resp1.data['reservation']['confirmation_code']

        # Second request with same idempotency key
        resp2 = self.client.post('/api/v1/reservations/', payload, format='json')
        assert resp2.status_code == status.HTTP_201_CREATED
        code2 = resp2.data['reservation']['confirmation_code']

        # Must return the same confirmation code without creating a second reservation
        assert code1 == code2
        assert Reservation.objects.filter(idempotency_key='idem-duplicate-prevent-key').count() == 1

    def test_cancellation_releases_inventory(self):
        today = date.today()
        check_in = today + timedelta(days=20)
        check_out = today + timedelta(days=22)

        reservation = ReservationService.create_reservation(
            organization=self.org,
            property_obj=self.property,
            guest=self.guest,
            room_type_id=self.room_type.id,
            check_in_date=check_in,
            check_out_date=check_out
        )

        avail_during = RoomAvailability.objects.get(
            property=self.property,
            room_type=self.room_type,
            date=check_in
        )
        assert avail_during.available_rooms == 1
        assert avail_during.locked_rooms == 1

        # Cancel reservation
        cancel_url = f'/api/v1/reservations/{reservation.id}/cancel/'
        cancel_response = self.client.post(cancel_url)

        assert cancel_response.status_code == status.HTTP_200_OK
        assert cancel_response.data['status'] == 'CANCELLED'

        # Verify inventory has been restored
        avail_after = RoomAvailability.objects.get(
            property=self.property,
            room_type=self.room_type,
            date=check_in
        )
        assert avail_after.available_rooms == 2
        assert avail_after.locked_rooms == 0

    def test_availability_search_uninitialized_dates_and_default_last_added_room(self):
        today = date.today()
        check_in = today + timedelta(days=45)
        check_out = today + timedelta(days=47)

        # No RoomAvailability rows exist 45 days out; read-only search must still return eligible rooms
        assert RoomAvailability.objects.filter(property=self.property, date=check_in).count() == 0

        resp = self.client.get('/api/v1/availability/search/', {
            'property_id': str(self.property.id),
            'check_in': check_in.strftime('%Y-%m-%d'),
            'check_out': check_out.strftime('%Y-%m-%d'),
            'adults': 2,
        })
        assert resp.status_code == status.HTTP_200_OK
        assert RoomAvailability.objects.filter(property=self.property, date=check_in).count() == 0
        assert len(resp.data['available_room_types']) == 1
        assert [r['room_number'] for r in resp.data['available_rooms']] == ['101', '102']
        assert resp.data['default_room_id'] == str(self.room_102.id)
        assert resp.data['default_room']['room_number'] == '102'
        assert resp.data['default_room']['is_default'] is True

        # If the last added room is NOT available (e.g. OCCUPIED), default_room must be None
        self.room_102.status = 'OCCUPIED'
        self.room_102.save(update_fields=['status'])

        resp_unavail = self.client.get('/api/v1/availability/search/', {
            'property_id': str(self.property.id),
            'check_in': check_in.strftime('%Y-%m-%d'),
            'check_out': check_out.strftime('%Y-%m-%d'),
            'adults': 2,
        })
        assert resp_unavail.status_code == status.HTTP_200_OK
        assert [r['room_number'] for r in resp_unavail.data['available_rooms']] == ['101']
        assert resp_unavail.data['default_room_id'] is None
        assert resp_unavail.data['default_room'] is None

        # Adding a newer AVAILABLE room (e.g. 100) makes that newly added room the default
        room_100 = Room.objects.create(
            property=self.property,
            room_type=self.room_type,
            room_number='100',
            status='AVAILABLE',
        )
        resp_new = self.client.get('/api/v1/availability/search/', {
            'property_id': str(self.property.id),
            'check_in': check_in.strftime('%Y-%m-%d'),
            'check_out': check_out.strftime('%Y-%m-%d'),
            'adults': 2,
        })
        assert resp_new.status_code == status.HTTP_200_OK
        assert resp_new.data['default_room_id'] == str(room_100.id)
        assert resp_new.data['default_room']['room_number'] == '100'

        # Overlapping reservation on the last added room removes it from eligible rooms and clears default
        ReservationService.create_reservation(
            organization=self.org,
            property_obj=self.property,
            guest=self.guest,
            room_type_id=self.room_type.id,
            check_in_date=check_in,
            check_out_date=check_out,
            allocated_room=room_100,
            idempotency_key='last-room-conflict-test',
        )
        resp_conflict = self.client.get('/api/v1/availability/search/', {
            'property_id': str(self.property.id),
            'check_in': check_in.strftime('%Y-%m-%d'),
            'check_out': check_out.strftime('%Y-%m-%d'),
            'adults': 2,
        })
        assert resp_conflict.status_code == status.HTTP_200_OK
        assert [r['room_number'] for r in resp_conflict.data['available_rooms']] == ['101']
        assert resp_conflict.data['default_room_id'] is None
        assert resp_conflict.data['default_room'] is None

    def test_newly_added_room_updates_sold_out_dates_and_early_checkout_releases_inventory(self):
        from apps.frontoffice.services import FrontOfficeService

        today = date.today()
        check_in = today
        check_out = today + timedelta(days=3)

        # Book both existing rooms (101 and 102) so the category is sold out for [today .. today+3)
        res_1 = ReservationService.create_reservation(
            organization=self.org,
            property_obj=self.property,
            guest=self.guest,
            room_type_id=self.room_type.id,
            check_in_date=check_in,
            check_out_date=check_out,
            allocated_room=self.room_101,
            idempotency_key='sold-out-101',
        )
        ReservationService.create_reservation(
            organization=self.org,
            property_obj=self.property,
            guest=self.guest,
            room_type_id=self.room_type.id,
            check_in_date=check_in,
            check_out_date=check_out,
            allocated_room=self.room_102,
            idempotency_key='sold-out-102',
        )

        # Add a new AVAILABLE room (103) AFTER RoomAvailability rows were locked at total=2, avail=0
        room_103 = Room.objects.create(
            property=self.property,
            room_type=self.room_type,
            room_number='103',
            status='AVAILABLE',
        )

        # Search must immediately surface Room 103 as available & default
        search_resp = self.client.get('/api/v1/availability/search/', {
            'property_id': str(self.property.id),
            'check_in': check_in.strftime('%Y-%m-%d'),
            'check_out': check_out.strftime('%Y-%m-%d'),
            'adults': 2,
        })
        assert search_resp.status_code == status.HTTP_200_OK
        assert [r['room_number'] for r in search_resp.data['available_rooms']] == ['103']
        assert search_resp.data['default_room_id'] == str(room_103.id)

        # Creating a reservation for Room 103 succeeds (ensure_availability_records syncs total_rooms=3)
        res_3_resp = self.client.post('/api/v1/reservations/', {
            'property_id': str(self.property.id),
            'guest_id': str(self.guest.id),
            'room_type_id': str(self.room_type.id),
            'room_id': str(room_103.id),
            'check_in_date': check_in.strftime('%Y-%m-%d'),
            'check_out_date': check_out.strftime('%Y-%m-%d'),
            'total_adults': 2,
            'idempotency_key': 'new-room-103-booking',
        }, format='json')
        assert res_3_resp.status_code == status.HTTP_201_CREATED

        # Check-in, settle folio, and early check-out of res_1 releases remaining nights back to RoomAvailability
        from apps.billing.models import Folio
        from apps.payments.services import PaymentService
        FrontOfficeService.check_in(res_1, self.room_101, checked_in_by=self.staff_user, is_id_verified=True)
        folio = Folio.objects.get(reservation=res_1)
        PaymentService.record_payment(
            folio=folio,
            amount=folio.balance,
            payment_method='CREDIT_CARD',
            gateway='MANUAL_CASH',
            idempotency_key='settle-101-early-co',
            recorded_by=self.staff_user,
        )
        FrontOfficeService.check_out(res_1, checked_out_by=self.staff_user)

        avail_after_co = RoomAvailability.objects.get(
            property=self.property,
            room_type=self.room_type,
            date=check_in,
        )
        assert avail_after_co.available_rooms == 1
        assert avail_after_co.locked_rooms == 2

    def test_walk_in_reservation_with_times_and_auto_check_in(self):
        today = date.today()
        check_in = today
        check_out = today + timedelta(days=2)

        resp = self.client.post('/api/v1/reservations/', {
            'propertyId': str(self.property.id),
            'guest': {
                'firstName': 'Maya',
                'lastName': 'Lin',
                'email': 'maya.lin@example.com',
                'phone': '+15550198',
            },
            'roomId': str(self.room_102.id),
            'roomTypeId': str(self.room_type.id),
            'checkInDate': check_in.strftime('%Y-%m-%d'),
            'checkOutDate': check_out.strftime('%Y-%m-%d'),
            'checkInTime': '14:30',
            'checkOutTime': '11:15',
            'totalAdults': 2,
            'channel': 'walk_in',
            'autoCheckIn': True,
            'idempotency_key': 'walkin-autocheckin-001',
        }, format='json')
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.data['success'] is True

        res_data = resp.data['reservation']
        assert res_data['status'] == 'IN_HOUSE'
        assert res_data['source'] == 'WALK_IN'
        assert res_data['check_in_time'] == '14:30:00'
        assert res_data['check_out_time'] == '11:15:00'

        res_obj = Reservation.objects.get(id=res_data['id'])
        assert res_obj.status == 'IN_HOUSE'
        assert str(res_obj.check_in_time) == '14:30:00'
        assert str(res_obj.check_out_time) == '11:15:00'

        self.room_102.refresh_from_db()
        assert self.room_102.status == 'OCCUPIED'

        # Verify GET /api/v1/reservations/{id}/ also exposes persisted check_in_time & check_out_time
        get_resp = self.client.get(f"/api/v1/reservations/{res_data['id']}/")
        assert get_resp.status_code == status.HTTP_200_OK
        assert get_resp.data['check_in_time'] == '14:30:00'
        assert get_resp.data['check_out_time'] == '11:15:00'
