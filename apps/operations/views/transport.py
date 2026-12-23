"""Transport, Fleet, Driver, Vendor, Dispatch, and Trip Folio views."""
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from ..models import Driver, TransportTrip, TransportVehicle
from ..permissions import IsTransportStaff
from ..selectors import (
    get_transport_drivers_for_user,
    get_transport_trips_for_user,
    get_transport_vehicles_for_user,
)
from ..serializers import (
    serialize_transport_driver,
    serialize_transport_trip,
    serialize_transport_vehicle,
)
from ..services import TransportService
from .helpers import _is_uuid, _require_org


class TransportTripsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]

    def initial(self, request, *args, **kwargs):
        if request.method == 'POST':
            self.action = 'dispatch'
        else:
            self.action = None
        super().initial(request, *args, **kwargs)

    def get(self, request, pk=None):
        qs = get_transport_trips_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
        )
        if pk:
            trip = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(trip_number=pk).first()
            if not trip:
                return Response({"error": "Trip not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, trip)
            return Response(serialize_transport_trip(trip, viewer=request.user))
        return Response([serialize_transport_trip(t, viewer=request.user) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        trip, event = TransportService.create_trip(org, request.user, request.data, request=request)
        if trip is None:
            return Response(
                {"success": False, "error": "No open folio found for transport charge posting."},
                status=status.HTTP_404_NOT_FOUND,
            )
        resp_data = serialize_transport_trip(trip, viewer=request.user)
        if event is not None:
            resp_data["folioId"] = str(event.folio_id)
            resp_data["chargeEventId"] = event.event_id
        return Response(resp_data, status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = get_transport_trips_for_user(request.user)
        trip = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(trip_number=pk).first()
        if not trip:
            return Response({"error": "Trip not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, trip)
        updated = TransportService.transition_trip_status(
            trip,
            new_status=request.data.get("status"),
            data=request.data,
            actor=request.user,
        )
        return Response(serialize_transport_trip(updated, viewer=request.user))


class DispatchTripView(APIView):
    """Dispatcher/Manager action endpoint for vehicle and driver assignment."""
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]
    action = 'dispatch'

    def post(self, request, pk=None):
        qs = TransportTrip.objects.for_user(request.user)
        trip = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(trip_number=pk).first()
        if not trip:
            return Response({"error": "Trip not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, trip)
        updated = TransportService.dispatch_trip(trip, request.data, actor=request.user)
        return Response(serialize_transport_trip(updated, viewer=request.user))


class TransportTripFolioView(APIView):
    """Dedicated endpoint to post an existing TransportTrip to a guest room folio."""
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]
    action = 'bill_folio'

    def post(self, request, pk=None):
        qs = TransportTrip.objects.for_user(request.user)
        trip = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(trip_number=pk).first()
        if not trip:
            return Response({"error": "Trip not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, trip)
        result = TransportService.post_trip_to_folio(trip, request.user, request.data)
        if result is None:
            return Response(
                {"success": False, "error": "No open folio found for transport charge posting."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(result, status=status.HTTP_200_OK)


class TransportVehiclesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]

    def initial(self, request, *args, **kwargs):
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            self.action = 'manage_fleet'
        else:
            self.action = None
        super().initial(request, *args, **kwargs)

    def get(self, request, pk=None):
        qs = get_transport_vehicles_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
        )
        if pk:
            vehicle = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(license_plate=pk).first()
            if not vehicle:
                return Response({"error": "Vehicle not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_transport_vehicle(vehicle))
        return Response([serialize_transport_vehicle(v) for v in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        vehicle = TransportService.create_vehicle(org, request.user, request.data, request=request)
        return Response(serialize_transport_vehicle(vehicle), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = TransportVehicle.objects.for_user(request.user)
        vehicle = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(license_plate=pk).first()
        if not vehicle:
            return Response({"error": "Vehicle not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, vehicle)
        updated = TransportService.update_vehicle(vehicle, request.data)
        return Response(serialize_transport_vehicle(updated))

    def delete(self, request, pk=None):
        qs = TransportVehicle.objects.for_user(request.user)
        vehicle = (qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(license_plate=pk).first()) if pk else None
        if not vehicle:
            return Response({"error": "Vehicle not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, vehicle)
        TransportService.delete_vehicle(vehicle, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TransportDriversView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsTransportStaff]

    def initial(self, request, *args, **kwargs):
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            self.action = 'manage_fleet'
        else:
            self.action = None
        super().initial(request, *args, **kwargs)

    def get(self, request, pk=None):
        qs = get_transport_drivers_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
        )
        if pk:
            driver = qs.filter(id=pk).first() if _is_uuid(pk) else None
            if not driver:
                return Response({"error": "Driver not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_transport_driver(driver, viewer=request.user))
        return Response([serialize_transport_driver(d, viewer=request.user) for d in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        driver = TransportService.create_driver(org, request.user, request.data, request=request)
        return Response(serialize_transport_driver(driver, viewer=request.user), status=status.HTTP_201_CREATED)
