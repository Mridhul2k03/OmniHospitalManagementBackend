"""
Front office serializers and viewsets.
"""
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from common.permissions import HasResourcePermission, IsShareholderReadOnly
from common.tenancy.access import filter_queryset_by_property_scope
from .models import StayLog
from .serializers import (
    StayLogSerializer,
    CheckInRequestSerializer,
    CheckOutRequestSerializer,
    RoomTransferRequestSerializer,
)
from .services import FrontOfficeService
from apps.reservations.models import Reservation
from apps.rooms.models import Room


class FrontOfficeViewSet(viewsets.GenericViewSet):
    permission_classes = [HasResourcePermission('frontoffice'), IsShareholderReadOnly]
    serializer_class = StayLogSerializer

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return StayLog.objects.none()
        return StayLog.objects.for_user(user).select_related('property', 'reservation', 'guest', 'room')

    @action(detail=False, methods=['post'], url_path='check-in')
    def check_in(self, request):
        serializer = CheckInRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        reservation = get_object_or_404(
            Reservation.objects.for_user(request.user),
            id=data['reservation_id'],
        )
        room = get_object_or_404(
            filter_queryset_by_property_scope(Room.objects.select_related('property'), request.user),
            id=data['room_id'],
        )

        stay_log = FrontOfficeService.check_in(
            reservation=reservation,
            room=room,
            checked_in_by=request.user,
            is_id_verified=data['is_id_verified'],
            signature_url=data.get('signature_url', ''),
            key_cards_issued=data.get('key_cards_issued', 1)
        )

        return Response({
            'success': True,
            'stay_log': StayLogSerializer(stay_log).data,
            'reservation_status': reservation.status,
            'room_status': room.status
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='check-out')
    def check_out(self, request):
        serializer = CheckOutRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        reservation = get_object_or_404(
            Reservation.objects.for_user(request.user),
            id=data['reservation_id'],
        )

        stay_log = FrontOfficeService.check_out(
            reservation=reservation,
            checked_out_by=request.user
        )

        return Response({
            'success': True,
            'message': f"Reservation {reservation.confirmation_code} checked out successfully.",
            'reservation_status': reservation.status,
            'stay_log': StayLogSerializer(stay_log).data if stay_log else None
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='transfer-room')
    def transfer_room(self, request):
        serializer = RoomTransferRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        reservation = get_object_or_404(
            Reservation.objects.for_user(request.user),
            id=data['reservation_id'],
        )
        new_room = get_object_or_404(
            filter_queryset_by_property_scope(Room.objects.select_related('property'), request.user),
            id=data['new_room_id'],
        )

        stay_log = FrontOfficeService.transfer_room(
            reservation=reservation,
            new_room=new_room
        )

        return Response({
            'success': True,
            'message': f"Guest transferred to Room {new_room.room_number}.",
            'stay_log': StayLogSerializer(stay_log).data
        }, status=status.HTTP_200_OK)


class StayLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StayLogSerializer
    permission_classes = [HasResourcePermission('frontoffice'), IsShareholderReadOnly]
    filterset_fields = ['property', 'room', 'is_id_verified']
    search_fields = ['reservation__confirmation_code', 'guest__first_name', 'guest__last_name']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return StayLog.objects.none()
        return StayLog.objects.for_user(user).select_related('property', 'reservation', 'guest', 'room')
