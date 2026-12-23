"""
Reservation serializers and viewsets.
"""
import uuid
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from common.permissions import HasResourcePermission, IsGuestSelfOnly, IsShareholderReadOnly
from common.tenancy.access import (
    filter_queryset_by_property_scope,
    resolve_effective_organization,
    validate_tenant_and_property_access,
)
from .models import Reservation
from .selectors import filter_today_arrivals, filter_today_departures, filter_in_house
from .serializers import (
    ModifyReservationRequestSerializer,
    ReservationRoomSerializer,
    ReservationSerializer,
    CreateReservationRequestSerializer,
)
from .services import ReservationService
from apps.guests.models import GuestProfile
from apps.properties.models import Property
from apps.rooms.models import RoomType


class ReservationViewSet(viewsets.ModelViewSet):
    serializer_class = ReservationSerializer
    permission_classes = [HasResourcePermission('reservations'), IsShareholderReadOnly]
    filterset_fields = ['property', 'status', 'source', 'check_in_date', 'check_out_date']
    search_fields = ['confirmation_code', 'guest__first_name', 'guest__last_name', 'guest__email']

    def get_queryset(self):
        return (
            Reservation.objects.for_user(self.request.user)
            .select_related('guest', 'property')
            .prefetch_related('reservation_rooms__room_type', 'reservation_rooms__allocated_room')
        )

    def create(self, request, *args, **kwargs):
        serializer = CreateReservationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        raw_guest = data.get('guest') or {}
        first_name = data.get('guest_first_name') or raw_guest.get('firstName') or raw_guest.get('first_name') or 'Valued'
        last_name = data.get('guest_last_name') or raw_guest.get('lastName') or raw_guest.get('last_name') or 'Guest'
        email = data.get('guest_email') or raw_guest.get('email') or f"guest-{uuid.uuid4().hex[:6]}@example.com"
        phone = data.get('guest_phone') or raw_guest.get('phone') or raw_guest.get('phoneNumber') or '+1 555-0100'

        check_in_date = data.get('check_in_date') or data.get('checkInDate')
        check_out_date = data.get('check_out_date') or data.get('checkOutDate')

        if not check_in_date or not check_out_date:
            return Response(
                {'success': False, 'error': {'code': 'MISSING_DATES', 'message': 'check_in_date and check_out_date are required.'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        org = resolve_effective_organization(request.user)
        if not org:
            return Response(
                {'success': False, 'error': {'code': 'NO_ORGANIZATION', 'message': 'Active organization context is required.'}},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Resolve Room & RoomType within authorized org + property scope
        specific_room_id = data.get('room_id') or data.get('roomId')
        allocated_room = None
        if specific_room_id:
            from apps.rooms.models import Room
            allocated_room = get_object_or_404(
                filter_queryset_by_property_scope(Room.objects.select_related('property'), request.user),
                id=specific_room_id,
            )

        property_id = data.get('property_id') or data.get('propertyId')
        property_obj = None
        if property_id:
            property_obj = get_object_or_404(
                filter_queryset_by_property_scope(
                    Property.objects.for_user(request.user), request.user, property_field='self'
                ),
                id=property_id,
            )
            if allocated_room and allocated_room.property_id != property_obj.id:
                raise PermissionDenied("Allocated room does not belong to the selected property.")
        if not property_obj and allocated_room:
            property_obj = allocated_room.property
        if not property_obj:
            property_obj = filter_queryset_by_property_scope(
                Property.objects.for_user(request.user), request.user, property_field='self'
            ).first()

        if not property_obj:
            return Response({'success': False, 'error': {'code': 'NO_PROPERTY', 'message': 'No authorized property available.'}}, status=status.HTTP_400_BAD_REQUEST)

        validate_tenant_and_property_access(request.user, property_obj, label='Property')

        # Resolve or Create GuestProfile strictly within the same organization
        guest_id = data.get('guest_id') or data.get('guestId')
        guest = None
        if guest_id:
            guest = get_object_or_404(GuestProfile.objects.filter(organization=org), id=guest_id)
        if not guest:
            guest = GuestProfile.objects.filter(organization=org, email=email).first()
            if not guest:
                guest = GuestProfile.objects.create(
                    organization=org,
                    first_name=first_name,
                    last_name=last_name,
                    email=email,
                    phone_number=phone,
                    id_document_type='PASSPORT',
                    id_document_number=f"DOC-{uuid.uuid4().hex[:6].upper()}",
                    vip_status=False
                )

        room_type_id = data.get('room_type_id') or data.get('roomTypeId')
        if not room_type_id and allocated_room:
            room_type_id = allocated_room.room_type_id
        if room_type_id:
            rt = get_object_or_404(
                RoomType.objects.select_related('property'),
                id=room_type_id,
                property=property_obj,
            )
            room_type_id = rt.id
        else:
            rt = RoomType.objects.filter(property=property_obj).first()
            room_type_id = rt.id if rt else None

        if not room_type_id:
            return Response({'success': False, 'error': {'code': 'NO_ROOM_TYPE', 'message': 'No room category available for this property.'}}, status=status.HTTP_400_BAD_REQUEST)

        organization = org
        raw_source = (data.get('channel') or data.get('source') or 'DIRECT').strip().upper()
        source = 'OTA_BOOKING_COM' if raw_source == 'OTA' else raw_source
        room_count = data.get('quantity') or data.get('room_count') or 1
        check_in_time = data['check_in_time'] if data.get('check_in_time') is not None else data.get('checkInTime')
        check_out_time = data['check_out_time'] if data.get('check_out_time') is not None else data.get('checkOutTime')

        reservation = ReservationService.create_reservation(
            organization=organization,
            property_obj=property_obj,
            guest=guest,
            room_type_id=room_type_id,
            check_in_date=check_in_date,
            check_out_date=check_out_date,
            total_adults=data.get('total_adults') or data.get('totalAdults') or 1,
            total_children=data.get('total_children') or data.get('totalChildren') or 0,
            source=source,
            special_requests=data.get('special_requests') or data.get('specialRequests') or '',
            idempotency_key=data.get('idempotency_key'),
            allocated_room=allocated_room,
            room_count=room_count,
            check_in_time=check_in_time,
            check_out_time=check_out_time,
        )

        if allocated_room and (data.get('auto_check_in') or data.get('autoCheckIn')) and reservation.status in ('CONFIRMED', 'PENDING'):
            from apps.frontoffice.services import FrontOfficeService
            FrontOfficeService.check_in(
                reservation=reservation,
                room=allocated_room,
                checked_in_by=request.user if request.user.is_authenticated else None,
                is_id_verified=True,
                key_cards_issued=1
            )
            reservation.refresh_from_db()

        res_serializer = self.get_serializer(reservation)
        return Response({
            'success': True,
            'reservation': res_serializer.data
        }, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        return self._handle_modify(request, partial=kwargs.get('partial', False))

    def partial_update(self, request, *args, **kwargs):
        return self._handle_modify(request, partial=True)

    @action(detail=True, methods=['post', 'patch'], url_path='modify')
    def modify(self, request, pk=None):
        return self._handle_modify(request, partial=True)

    def _handle_modify(self, request, partial=True):
        reservation = self.get_object()
        if request.data.get('status') == 'CANCELLED':
            ReservationService.cancel_reservation(reservation)
            return Response({'success': True, 'reservation': self.get_serializer(reservation).data})

        req_ser = ModifyReservationRequestSerializer(data=request.data, partial=partial)
        req_ser.is_valid(raise_exception=True)
        d = req_ser.validated_data
        modify_kwargs = dict(
            reservation=reservation,
            check_in_date=d.get('check_in_date'),
            check_out_date=d.get('check_out_date'),
            room_type_id=d.get('room_type_id'),
            total_adults=d.get('total_adults'),
            total_children=d.get('total_children'),
            special_requests=d.get('special_requests'),
            source=d.get('source'),
        )
        if 'check_in_time' in d:
            modify_kwargs['check_in_time'] = d['check_in_time']
        if 'check_out_time' in d:
            modify_kwargs['check_out_time'] = d['check_out_time']
        if 'room_id' in d:
            modify_kwargs['room_id'] = d['room_id']

        updated = ReservationService.modify_reservation(**modify_kwargs)
        return Response({'success': True, 'reservation': self.get_serializer(updated).data})

    def perform_destroy(self, instance):
        if instance.status not in ('CANCELLED', 'NO_SHOW', 'CHECKED_OUT'):
            ReservationService.cancel_reservation(instance)
        else:
            instance.soft_delete()

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        reservation = self.get_object()
        reason = request.data.get('reason', 'Cancelled by operator')
        ReservationService.cancel_reservation(reservation)
        return Response({
            'success': True,
            'message': f"Reservation {reservation.confirmation_code} cancelled successfully. Reason: {reason}",
            'status': reservation.status
        })

    @action(detail=False, methods=['get'], url_path='my', permission_classes=[IsGuestSelfOnly])
    def my_reservations(self, request):
        """Self-scoped reservation lookup for authenticated GUEST (or staff) users."""
        org = resolve_effective_organization(request.user)
        if not org:
            return Response({'success': True, 'data': []})
        qs = (
            Reservation.objects.filter(organization=org, guest__email__iexact=request.user.email)
            .select_related('guest', 'property')
            .prefetch_related('reservation_rooms__room_type', 'reservation_rooms__allocated_room')
            .order_by('-check_in_date')
        )
        serializer = self.get_serializer(qs, many=True)
        return Response({'success': True, 'data': serializer.data})

    def get_object(self):
        lookup_url_kwarg = self.lookup_url_kwarg or self.lookup_field
        lookup_value = self.kwargs.get(lookup_url_kwarg)
        import uuid
        try:
            uuid.UUID(str(lookup_value))
            return super().get_object()
        except ValueError:
            queryset = self.filter_queryset(self.get_queryset())
            obj = queryset.filter(confirmation_code__iexact=lookup_value).first()
            if not obj:
                from django.http import Http404
                raise Http404(f"No reservation matching {lookup_value}")
            self.check_object_permissions(self.request, obj)
            return obj

    @action(detail=False, methods=['get'], url_path='today-arrivals')
    def today_arrivals(self, request):
        """Optimized query for arrivals expected on the current operational date."""
        qs = filter_today_arrivals(self.get_queryset())
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(qs, many=True)
        return Response({'success': True, 'data': serializer.data})

    @action(detail=False, methods=['get'], url_path='today-departures')
    def today_departures(self, request):
        """Departures scheduled for today."""
        qs = filter_today_departures(self.get_queryset())
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(qs, many=True)
        return Response({'success': True, 'data': serializer.data})

    @action(detail=False, methods=['get'], url_path='in-house')
    def in_house(self, request):
        """In-house guests manifest."""
        qs = filter_in_house(self.get_queryset())
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(qs, many=True)
        return Response({'success': True, 'data': serializer.data})

    @action(detail=True, methods=['post'], url_path='check-in')
    def check_in(self, request, pk=None):
        reservation = self.get_object()
        room_id = request.data.get('assignedRoomId') or request.data.get('room_id')
        from apps.rooms.models import Room
        from apps.frontoffice.services import FrontOfficeService
        if not room_id:
            res_room = reservation.reservation_rooms.first()
            if res_room and res_room.allocated_room:
                room = res_room.allocated_room
            else:
                room = Room.objects.filter(
                    property=reservation.property,
                    is_active=True,
                    status='AVAILABLE',
                ).first()
                if not room:
                    from rest_framework.exceptions import ValidationError as DRFValidationError
                    raise DRFValidationError("No clean available room ready for check-in.")
        else:
            room = get_object_or_404(
                filter_queryset_by_property_scope(Room.objects.select_related('property'), request.user),
                id=room_id,
                property=reservation.property,
            )

        stay_log = FrontOfficeService.check_in(
            reservation=reservation,
            room=room,
            checked_in_by=request.user if request.user.is_authenticated else None,
            is_id_verified=True,
            signature_url=request.data.get('signatureDataUrl', ''),
            key_cards_issued=request.data.get('keyCardCount', 1)
        )
        return Response({
            'success': True,
            'message': f"Guest checked into Room {room.room_number}.",
            'reservation': self.get_serializer(reservation).data,
            'stay_id': str(stay_log.id),
        })

    @action(detail=True, methods=['post'], url_path='check-out')
    def check_out(self, request, pk=None):
        reservation = self.get_object()
        from apps.frontoffice.services import FrontOfficeService
        stay_log = FrontOfficeService.check_out(
            reservation=reservation,
            checked_out_by=request.user if request.user.is_authenticated else None
        )
        return Response({
            'success': True,
            'message': f"Reservation {reservation.confirmation_code} successfully checked out.",
            'reservation': self.get_serializer(reservation).data,
        })

    @action(detail=True, methods=['post'], url_path='digital-checkin')
    def digital_checkin(self, request, pk=None):
        return self._perform_digital_checkin(request, self.get_object())

    @action(detail=True, methods=['post'], url_path='digital-check-in')
    def digital_check_in_detail(self, request, pk=None):
        return self._perform_digital_checkin(request, self.get_object())

    @action(detail=False, methods=['post'], url_path='digital-check-in')
    def digital_check_in_collection(self, request):
        code = request.data.get('confirmationCode') or request.data.get('confirmation_code') or request.data.get('reservation_code')
        if not code:
            return Response({'success': False, 'error': {'code': 'MISSING_CODE', 'message': 'confirmationCode is required'}}, status=status.HTTP_400_BAD_REQUEST)
        reservation = self.get_queryset().filter(confirmation_code__iexact=code).first()
        if not reservation:
            return Response({'success': False, 'error': {'code': 'NOT_FOUND', 'message': f'Reservation {code} not found'}}, status=status.HTTP_404_NOT_FOUND)
        return self._perform_digital_checkin(request, reservation)

    def _perform_digital_checkin(self, request, reservation):
        from apps.rooms.models import Room
        from apps.frontoffice.services import FrontOfficeService
        from apps.frontoffice.models import StayLog

        res_room = reservation.reservation_rooms.first()
        room = res_room.allocated_room if (res_room and res_room.allocated_room) else Room.objects.filter(property=reservation.property, status='AVAILABLE').first()
        if not room:
            room = Room.objects.filter(property=reservation.property).first()

        stay_log = None
        if reservation.status in ('CONFIRMED', 'PENDING'):
            stay_log = FrontOfficeService.check_in(
                reservation=reservation,
                room=room,
                checked_in_by=None,
                is_id_verified=True,
                signature_url=request.data.get('signatureBase64', ''),
                key_cards_issued=1
            )
        else:
            stay_log = StayLog.objects.filter(reservation=reservation).first()
            if stay_log and request.data.get('signatureBase64'):
                stay_log.signature_url = request.data.get('signatureBase64')
                stay_log.save(update_fields=['signature_url'])

        room_no = (room.room_number if room else (stay_log.room.room_number if stay_log and stay_log.room else "101"))
        return Response({
            'status': 'confirmed',
            'message': f"Digital pre-arrival check-in confirmed for {reservation.confirmation_code}. Room {room_no}.",
            'qrCode': f"OMNI-KEY-{reservation.confirmation_code}-{room_no}",
            'roomNumber': room_no,
            'data': {
                'stay_id': str(stay_log.id) if stay_log else '',
                'room_number': room_no,
                'guest_name': reservation.guest.full_name,
            }
        })

