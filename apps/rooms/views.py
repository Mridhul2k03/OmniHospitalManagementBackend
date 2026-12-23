import uuid
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError as DRFValidationError
from rest_framework.response import Response
from common.permissions import HasResourcePermission, IsShareholderReadOnly, IsSuperAdmin
from common.tenancy.access import (
    filter_queryset_by_property_scope,
    resolve_effective_organization,
    validate_tenant_and_property_access,
)
from apps.properties.models import Property
from .models import RoomAmenity, RoomType, Room, RatePlan, RoomRate
from .serializers import (
    RoomAmenitySerializer,
    RoomTypeSerializer,
    RoomSerializer,
    RatePlanSerializer,
    RoomRateSerializer,
)


def _resolve_target_property(user, property_obj, resource_label: str = 'resource'):
    """
    Resolve and authorize the target Property for room/rate creation.
    Distinguishes missing organization properties (400) from property-scope denial (403).
    """
    if property_obj is not None:
        validate_tenant_and_property_access(user, property_obj, label='Property')
        return property_obj

    org = resolve_effective_organization(user)
    if not org:
        raise PermissionDenied("An active organization context is required.")

    resolved = filter_queryset_by_property_scope(
        Property.objects.for_user(user), user, property_field='self'
    ).first()
    if resolved is not None:
        return resolved

    if not Property.objects.filter(organization=org).exists():
        raise DRFValidationError({
            'property': (
                f"No active property exists for organization '{org.name}'. "
                f"Create a property first before creating a {resource_label}."
            )
        })

    raise PermissionDenied(f"An authorized property is required to create a {resource_label}.")


class RoomAmenityViewSet(viewsets.ModelViewSet):
    queryset = RoomAmenity.objects.all()
    serializer_class = RoomAmenitySerializer
    permission_classes = [HasResourcePermission('rooms')]

    def get_permissions(self):
        if self.request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            return [IsSuperAdmin()]
        return [HasResourcePermission('rooms')()]


class RoomTypeViewSet(viewsets.ModelViewSet):
    serializer_class = RoomTypeSerializer
    permission_classes = [HasResourcePermission('rooms'), IsShareholderReadOnly]
    filterset_fields = ['property', 'is_active']
    search_fields = ['name', 'code']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return RoomType.objects.none()
        qs = RoomType.objects.select_related('property').prefetch_related('amenities')
        return filter_queryset_by_property_scope(qs, user, property_field='property')

    def perform_create(self, serializer):
        user = self.request.user
        property_obj = _resolve_target_property(
            user,
            serializer.validated_data.get('property'),
            resource_label='room type',
        )

        name = serializer.validated_data.get('name', 'Room Type')
        code = serializer.validated_data.get('code')
        if not code:
            base_slug = slugify(name)[:24] or 'rt'
            code = f"{base_slug}-{str(uuid.uuid4())[:6]}"

        serializer.save(property=property_obj, code=code)


class RoomViewSet(viewsets.ModelViewSet):
    serializer_class = RoomSerializer
    permission_classes = [HasResourcePermission('rooms'), IsShareholderReadOnly]
    filterset_fields = ['property', 'room_type', 'status', 'is_active']
    search_fields = ['room_number']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return Room.objects.none()
        qs = Room.objects.select_related('property', 'room_type', 'floor')
        return filter_queryset_by_property_scope(qs, user, property_field='property')

    def perform_create(self, serializer):
        user = self.request.user
        role = getattr(user, 'role', '')
        allowed_roles = (
            'SUPER_ADMIN', 'ORG_ADMIN', 'PROPERTY_MANAGER',
            'PRESIDENT', 'VICE_PRESIDENT', 'CEO', 'OPERATIONS_DIRECTOR'
        )
        if not (user.is_superuser or role in allowed_roles):
            raise PermissionDenied("Only administrative or management personnel can create rooms.")

        property_obj = _resolve_target_property(
            user,
            serializer.validated_data.get('property'),
            resource_label='room',
        )

        room_type_obj = serializer.validated_data.get('room_type')
        if room_type_obj is not None:
            validate_tenant_and_property_access(user, room_type_obj, label='RoomType')
            if room_type_obj.property_id != property_obj.id:
                raise PermissionDenied("Room type must belong to the same property.")
        else:
            room_type_obj = RoomType.objects.filter(property=property_obj).first()
            if not room_type_obj:
                room_type_obj = RoomType.objects.create(
                    property=property_obj,
                    name='Standard Suite',
                    code=f"STD-{str(uuid.uuid4())[:6].upper()}",
                    base_price=250.00,
                    max_occupancy=2
                )

        floor_obj = serializer.validated_data.get('floor')
        if floor_obj is not None and floor_obj.building.property_id != property_obj.id:
            raise PermissionDenied("Floor must belong to the same property.")

        from apps.organizations.services import SubscriptionEntitlementService
        SubscriptionEntitlementService.assert_can_create_room(property_obj.organization)

        serializer.save(property=property_obj, room_type=room_type_obj)

    def perform_update(self, serializer):
        instance = serializer.instance
        prop = serializer.validated_data.get('property', instance.property)
        validate_tenant_and_property_access(self.request.user, prop, label='Property')
        rt = serializer.validated_data.get('room_type', instance.room_type)
        if rt is not None:
            validate_tenant_and_property_access(self.request.user, rt, label='RoomType')
            if rt.property_id != prop.id:
                raise PermissionDenied("Room type must belong to the same property.")
        new_status = serializer.validated_data.get('status')
        if new_status and new_status != instance.status:
            from django.core.exceptions import ValidationError as DjangoValidationError
            from rest_framework.exceptions import ValidationError as DRFValidationError
            from common.pms_states import validate_room_transition
            try:
                validate_room_transition(instance.status, new_status)
            except DjangoValidationError as exc:
                raise DRFValidationError(exc.message)
        serializer.save()

    @action(detail=True, methods=['post'], url_path='status-transition')
    def status_transition(self, request, pk=None):
        """State machine transition endpoint for room status."""
        room = self.get_object()
        new_status = request.data.get('status')
        reason = request.data.get('reason', '')

        valid_statuses = [choice[0] for choice in Room.STATUS_CHOICES]
        if new_status not in valid_statuses:
            return Response(
                {'success': False, 'error': {'code': 'INVALID_STATUS', 'message': f'Unknown room status: {new_status}. Valid: {valid_statuses}'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        from django.core.exceptions import ValidationError as DjangoValidationError
        from common.pms_states import validate_room_transition, validate_room_assignable

        old_status = room.status
        try:
            validate_room_transition(old_status, new_status)
        except DjangoValidationError as exc:
            return Response(
                {'success': False, 'error': {'code': 'INVALID_TRANSITION', 'message': exc.message}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if new_status == 'AVAILABLE':
            from apps.operations.models import MaintenanceTicket
            if MaintenanceTicket.objects.filter(
                room=room,
                blocks_room=True,
                status__in=('open', 'triaged', 'assigned', 'in_progress', 'on_hold', 'waiting_parts', 'waiting_vendor'),
            ).exists():
                return Response(
                    {
                        'success': False,
                        'error': {
                            'code': 'MAINTENANCE_BLOCKED',
                            'message': f'Room {room.room_number} cannot become AVAILABLE while blocked by an open maintenance ticket.',
                        },
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        room.status = new_status
        room.is_active = new_status not in ('OUT_OF_ORDER', 'BLOCKED')

        room.save(update_fields=['status', 'is_active'])

        from apps.operations.services.events import OperationalEventService
        OperationalEventService.emit(
            organization=room.property.organization,
            channel='room_status',
            event_type='ROOM_STATUS_CHANGED',
            entity_type='Room',
            entity_id=room.id,
            payload={
                'roomId': str(room.id),
                'roomNumber': room.room_number,
                'propertyId': str(room.property_id),
                'oldStatus': old_status,
                'status': new_status,
                'reason': reason,
            },
            property_obj=room.property,
        )

        return Response({
            'success': True,
            'data': RoomSerializer(room).data,
            'message': f'Room {room.room_number} transitioned from {old_status} to {new_status}.',
        })

    @action(detail=True, methods=['post'], url_path='transfer')
    def transfer(self, request, pk=None):
        current_room = self.get_object()
        target_room_id = request.data.get('targetRoomId') or request.data.get('target_room_id')
        reason = request.data.get('reason', 'Operational transfer')
        
        target_room = get_object_or_404(
            self.get_queryset(),
            id=target_room_id,
        )

        from apps.frontoffice.models import StayLog
        from apps.frontoffice.services import FrontOfficeService
        stay_log = StayLog.objects.filter(room=current_room, check_out_time__isnull=True).last()
        if stay_log:
            FrontOfficeService.transfer_room(reservation=stay_log.reservation, new_room=target_room)
        else:
            from django.core.exceptions import ValidationError as DjangoValidationError
            from common.pms_states import validate_room_assignable
            from rest_framework.exceptions import ValidationError as DRFValidationError
            try:
                validate_room_assignable(target_room, for_checkin=True)
            except DjangoValidationError as exc:
                raise DRFValidationError(exc.message)
            current_room.status = 'DIRTY'
            current_room.save(update_fields=['status'])
            target_room.status = 'OCCUPIED'
            target_room.save(update_fields=['status'])
            from apps.operations.services.events import OperationalEventService
            OperationalEventService.emit(
                organization=current_room.property.organization,
                channel='room_status',
                event_type='ROOM_STATUS_CHANGED',
                entity_type='Room',
                entity_id=current_room.id,
                payload={'roomId': str(current_room.id), 'roomNumber': current_room.room_number, 'status': 'DIRTY', 'reason': reason},
                property_obj=current_room.property,
            )
            OperationalEventService.emit(
                organization=target_room.property.organization,
                channel='room_status',
                event_type='ROOM_STATUS_CHANGED',
                entity_type='Room',
                entity_id=target_room.id,
                payload={'roomId': str(target_room.id), 'roomNumber': target_room.room_number, 'status': 'OCCUPIED', 'reason': reason},
                property_obj=target_room.property,
            )

        return Response({
            'success': True,
            'message': f"Transferred from {current_room.room_number} to {target_room.room_number}. Reason: {reason}",
            'sourceRoom': RoomSerializer(current_room).data,
            'targetRoom': RoomSerializer(target_room).data,
        })


class RatePlanViewSet(viewsets.ModelViewSet):
    serializer_class = RatePlanSerializer
    permission_classes = [HasResourcePermission('rooms'), IsShareholderReadOnly]
    filterset_fields = ['property', 'room_type', 'meal_plan', 'is_active']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return RatePlan.objects.none()
        return filter_queryset_by_property_scope(
            RatePlan.objects.select_related('property', 'room_type'),
            user,
            property_field='property',
        )

    def perform_create(self, serializer):
        prop = serializer.validated_data.get('property')
        room_type = serializer.validated_data.get('room_type')
        if prop:
            validate_tenant_and_property_access(self.request.user, prop, label='Property')
        if room_type:
            validate_tenant_and_property_access(self.request.user, room_type, label='RoomType')
            if prop and room_type.property_id != prop.id:
                raise PermissionDenied("Room type must belong to the selected property.")
        serializer.save()


class RoomRateViewSet(viewsets.ModelViewSet):
    serializer_class = RoomRateSerializer
    permission_classes = [HasResourcePermission('rooms'), IsShareholderReadOnly]
    filterset_fields = ['rate_plan', 'date']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return RoomRate.objects.none()
        return filter_queryset_by_property_scope(
            RoomRate.objects.select_related('rate_plan', 'rate_plan__property'),
            user,
            property_field='rate_plan__property',
        )

    def perform_create(self, serializer):
        rate_plan = serializer.validated_data.get('rate_plan')
        if rate_plan:
            validate_tenant_and_property_access(self.request.user, rate_plan, label='RatePlan')
        serializer.save()
