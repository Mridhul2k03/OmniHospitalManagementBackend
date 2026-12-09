import uuid
from django.utils.text import slugify
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from common.permissions import HasResourcePermission, IsShareholderReadOnly
from common.tenancy.access import (
    filter_queryset_by_property_scope,
    resolve_effective_organization,
    validate_tenant_and_property_access,
)
from .models import Property, Building, Floor
from .serializers import FloorSerializer, BuildingSerializer, PropertySerializer


class PropertyViewSet(viewsets.ModelViewSet):
    serializer_class = PropertySerializer
    permission_classes = [HasResourcePermission('properties'), IsShareholderReadOnly]
    filterset_fields = ['property_type', 'city', 'state', 'country', 'is_active']
    search_fields = ['name', 'code', 'city', 'contact_email']

    def get_queryset(self):
        return filter_queryset_by_property_scope(
            Property.objects.for_user(self.request.user),
            self.request.user,
            property_field='self',
        )

    def perform_create(self, serializer):
        from apps.organizations.services import SubscriptionEntitlementService

        org = resolve_effective_organization(self.request.user)
        if not org:
            raise PermissionDenied("Active organization context is required.")
        if self.request.user.is_superuser or getattr(self.request.user, 'role', '') == 'SUPER_ADMIN':
            target_org = serializer.validated_data.get('organization') or org
            SubscriptionEntitlementService.assert_can_create_property(target_org)
            serializer.save(organization=target_org)
        else:
            SubscriptionEntitlementService.assert_can_create_property(org)
            serializer.save(organization=org)

    def perform_update(self, serializer):
        if self.request.user.is_superuser or getattr(self.request.user, 'role', '') == 'SUPER_ADMIN':
            serializer.save()
        else:
            serializer.save(organization=serializer.instance.organization)

    @action(detail=True, methods=['get'])
    def buildings(self, request, pk=None):
        property_obj = self.get_object()
        buildings = property_obj.buildings.all()
        serializer = BuildingSerializer(buildings, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get', 'patch', 'put'], url_path='policies')
    def policies(self, request, pk=None):
        property_obj = self.get_object()
        if request.method == 'GET':
            return Response({
                'id': str(property_obj.id),
                'name': property_obj.name,
                'checkInTime': getattr(property_obj, 'check_in_time', '15:00'),
                'checkOutTime': getattr(property_obj, 'check_out_time', '11:00'),
                'stateTaxRate': float(getattr(property_obj, 'state_tax_rate', 8.875)),
                'cityUnitFee': float(getattr(property_obj, 'city_unit_fee', 1.50)),
                'baseCurrency': getattr(property_obj, 'currency', 'USD'),
                'phone': getattr(property_obj, 'contact_phone', '') or '',
                'email': getattr(property_obj, 'contact_email', '') or '',
                'address': getattr(property_obj, 'address', '') or '',
            })

        data = request.data
        if 'name' in data:
            property_obj.name = data['name']
        if 'checkInTime' in data or 'check_in_time' in data:
            property_obj.check_in_time = data.get('checkInTime') or data.get('check_in_time')
        if 'checkOutTime' in data or 'check_out_time' in data:
            property_obj.check_out_time = data.get('checkOutTime') or data.get('check_out_time')
        if 'phone' in data or 'contact_phone' in data:
            property_obj.contact_phone = data.get('phone') or data.get('contact_phone')
        if 'email' in data or 'contact_email' in data:
            property_obj.contact_email = data.get('email') or data.get('contact_email')
        if 'address' in data:
            property_obj.address = data['address']
        if 'baseCurrency' in data or 'currency' in data:
            property_obj.currency = data.get('baseCurrency') or data.get('currency')
        property_obj.save()
        return Response({
            'success': True,
            'message': 'Property policies and profile updated successfully.',
            'data': {
                'id': str(property_obj.id),
                'name': property_obj.name,
                'checkInTime': property_obj.check_in_time,
                'checkOutTime': property_obj.check_out_time,
                'stateTaxRate': float(getattr(property_obj, 'state_tax_rate', 8.875)),
                'cityUnitFee': float(getattr(property_obj, 'city_unit_fee', 1.50)),
                'baseCurrency': property_obj.currency,
                'phone': property_obj.contact_phone,
                'email': property_obj.contact_email,
                'address': property_obj.address,
            }
        })


class BuildingViewSet(viewsets.ModelViewSet):
    serializer_class = BuildingSerializer
    permission_classes = [HasResourcePermission('properties'), IsShareholderReadOnly]
    filterset_fields = ['property']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return Building.objects.none()
        return filter_queryset_by_property_scope(
            Building.objects.select_related('property'),
            user,
            property_field='property',
        )

    def perform_create(self, serializer):
        user = self.request.user
        property_obj = serializer.validated_data.get('property')
        if property_obj is not None:
            validate_tenant_and_property_access(user, property_obj, label='Property')
        else:
            property_obj = filter_queryset_by_property_scope(
                Property.objects.for_user(user), user, property_field='self'
            ).first()
            if not property_obj:
                raise PermissionDenied("An authorized property is required to create a building.")

        name = serializer.validated_data.get('name', 'Main Wing')
        code = serializer.validated_data.get('code')
        if not code:
            code = f"{slugify(name)[:24] or 'bld'}-{str(uuid.uuid4())[:6]}"

        serializer.save(property=property_obj, code=code)

    @action(detail=True, methods=['get'])
    def floors(self, request, pk=None):
        building = self.get_object()
        floors = building.floors.all()
        serializer = FloorSerializer(floors, many=True)
        return Response(serializer.data)


class FloorViewSet(viewsets.ModelViewSet):
    serializer_class = FloorSerializer
    permission_classes = [HasResourcePermission('properties'), IsShareholderReadOnly]
    filterset_fields = ['building']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return Floor.objects.none()
        return filter_queryset_by_property_scope(
            Floor.objects.select_related('building', 'building__property'),
            user,
            property_field='building__property',
        )

    def perform_create(self, serializer):
        user = self.request.user
        building = serializer.validated_data.get('building')
        if building is not None:
            validate_tenant_and_property_access(user, building, label='Building')
            serializer.save()
            return

        property_obj = filter_queryset_by_property_scope(
            Property.objects.for_user(user), user, property_field='self'
        ).first()
        if not property_obj:
            raise PermissionDenied("An authorized property is required to create a floor.")

        building = Building.objects.filter(property=property_obj).first()
        if not building:
            building = Building.objects.create(
                property=property_obj,
                name=f"{property_obj.name} Main Tower",
                code=f"MAIN-{str(uuid.uuid4())[:6]}"
            )
        serializer.save(building=building)

