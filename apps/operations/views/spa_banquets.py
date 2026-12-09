"""Spa & Wellness and Banquets & Event Management API views."""
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from common.permissions.base import HasResourcePermission, IsShareholderReadOnly
from ..models import BanquetEvent, BanquetVenue, SpaAppointment, SpaService
from ..permissions import IsSpaStaff
from ..selectors import (
    get_banquet_events_for_user,
    get_banquet_venues_for_user,
    get_spa_appointments_for_user,
    get_spa_services_for_user,
)
from ..serializers import (
    serialize_banquet_event,
    serialize_banquet_venue,
    serialize_spa_appointment,
    serialize_spa_service,
)
from ..services import (
    BanquetEventService,
    BanquetVenueService,
    SpaAppointmentService,
    SpaServiceManager,
)
from .helpers import _is_uuid, _require_org


class SpaServicesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSpaStaff]

    def get(self, request, pk=None):
        qs = get_spa_services_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            category=request.query_params.get("category"),
            active_only=str(request.query_params.get("activeOnly", "")).lower() in ("1", "true"),
        )
        if pk:
            svc = qs.filter(id=pk).first() if _is_uuid(pk) else None
            if not svc:
                return Response({"error": "Spa service not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_spa_service(svc))
        return Response([serialize_spa_service(s) for s in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        svc = SpaServiceManager.create_service(org, request.user, request.data, request=request)
        return Response(serialize_spa_service(svc), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        target_id = pk or request.data.get("id")
        svc = SpaService.objects.for_user(request.user).filter(id=target_id).first() if _is_uuid(target_id) else None
        if not svc:
            return Response({"error": "Spa service not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, svc)
        updated = SpaServiceManager.update_service(svc, request.data)
        return Response(serialize_spa_service(updated))


class SpaAppointmentsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSpaStaff]

    def get(self, request, pk=None):
        qs = get_spa_appointments_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
            therapist=request.query_params.get("therapistName"),
        )
        if pk:
            apt = qs.filter(id=pk).first() if _is_uuid(pk) else None
            if not apt:
                return Response({"error": "Spa appointment not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, apt)
            return Response(serialize_spa_appointment(apt, viewer=request.user))
        return Response([serialize_spa_appointment(a, viewer=request.user) for a in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        apt, event = SpaAppointmentService.create_appointment(org, request.user, request.data, request=request)
        if apt is None:
            return Response(
                {"success": False, "error": "No open folio found for spa charge posting."},
                status=status.HTTP_404_NOT_FOUND,
            )
        resp_data = serialize_spa_appointment(apt, viewer=request.user)
        if event is not None:
            resp_data["folioId"] = str(event.folio_id)
            resp_data["chargeEventId"] = event.event_id
        return Response(resp_data, status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        target_id = pk or request.data.get("id")
        apt = SpaAppointment.objects.for_user(request.user).filter(id=target_id).first() if _is_uuid(target_id) else None
        if not apt:
            return Response({"error": "Spa appointment not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, apt)
        updated = SpaAppointmentService.update_appointment(apt, request.data, actor=request.user)
        return Response(serialize_spa_appointment(updated, viewer=request.user))


class SpaAppointmentFolioView(APIView):
    """Post an existing SpaAppointment charge to an open guest room folio."""
    permission_classes = [permissions.IsAuthenticated, IsSpaStaff]

    def post(self, request, pk=None):
        apt = SpaAppointment.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not apt:
            return Response({"error": "Spa appointment not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, apt)
        result = SpaAppointmentService.post_appointment_to_folio(apt, request.user, request.data)
        if result is None:
            return Response(
                {"success": False, "error": "No open folio found for spa charge posting."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(result, status=status.HTTP_200_OK)


class EventsVenuesView(APIView):
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('events'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        qs = get_banquet_venues_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            active_only=str(request.query_params.get("activeOnly", "")).lower() in ("1", "true"),
        )
        if pk:
            venue = qs.filter(id=pk).first() if _is_uuid(pk) else None
            if not venue:
                return Response({"error": "Venue not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_banquet_venue(venue))
        return Response([serialize_banquet_venue(v) for v in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        venue = BanquetVenueService.create_venue(org, request.user, request.data, request=request)
        return Response(serialize_banquet_venue(venue), status=status.HTTP_201_CREATED)


class EventsVenueAvailabilityView(APIView):
    """Check venue availability and capacity for proposed start/end dates."""
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('events'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        venue = BanquetVenue.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not venue:
            return Response({"error": "Venue not found"}, status=status.HTTP_404_NOT_FOUND)
        start_date = request.query_params.get("startDate", "")
        end_date = request.query_params.get("endDate", "")
        attendee_count = request.query_params.get("attendeeCount")
        setup_style = request.query_params.get("setupStyle")
        res = BanquetVenueService.check_venue_availability(
            venue,
            start_str=start_date,
            end_str=end_date,
            attendee_count=int(attendee_count) if attendee_count else None,
            setup_style=setup_style,
        )
        return Response({"venueId": str(venue.id), **res})


class EventsView(APIView):
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('events'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        qs = get_banquet_events_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
            venue_id=request.query_params.get("venueId"),
        )
        if pk:
            ev = qs.filter(id=pk).first() if _is_uuid(pk) else None
            if not ev:
                return Response({"error": "Event not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, ev)
            return Response(serialize_banquet_event(ev, viewer=request.user))
        return Response([serialize_banquet_event(e, viewer=request.user) for e in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        ev = BanquetEventService.create_event(org, request.user, request.data, request=request)
        return Response(serialize_banquet_event(ev, viewer=request.user), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        target_id = pk or request.data.get("id")
        ev = BanquetEvent.objects.for_user(request.user).filter(id=target_id).first() if _is_uuid(target_id) else None
        if not ev:
            return Response({"error": "Event not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, ev)
        updated = BanquetEventService.update_event(ev, request.data, actor=request.user)
        return Response(serialize_banquet_event(updated, viewer=request.user))


class EventsFolioView(APIView):
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('events'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        ev = BanquetEvent.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not ev:
            return Response({"error": "Event not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, ev)
        return Response(BanquetEventService.get_beo_breakdown(ev))

    def post(self, request, pk=None):
        ev = BanquetEvent.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not ev:
            return Response({"error": "Event not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, ev)
        result = BanquetEventService.post_event_to_folio(ev, request.user, request.data)
        if result is None:
            return Response(
                {"success": False, "error": "No open folio found for banquet event billing."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(result, status=status.HTTP_200_OK)
