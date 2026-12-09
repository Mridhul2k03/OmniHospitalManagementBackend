"""Kitchen Display System (KDS) and KOT API views."""
from django.db.models import Count
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from ..models import KOTTicket
from ..permissions import IsKitchenStaff
from ..selectors import (
    get_kitchen_stations_for_user,
    get_kot_tickets_for_user,
    get_operational_events_since,
)
from ..serializers import serialize_kitchen_station
from ..services import KitchenService, OperationalEventService
from .helpers import _is_uuid, _require_org


class KitchenStationsView(APIView):
    """List kitchen stations for KDS routing & filtering."""
    permission_classes = [permissions.IsAuthenticated, IsKitchenStaff]

    def get(self, request):
        qs = get_kitchen_stations_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            active_only=str(request.query_params.get("activeOnly", "true")).lower() in ("1", "true"),
        )
        return Response([serialize_kitchen_station(s) for s in qs])


class KitchenDisplaySummaryView(APIView):
    """Real-time Kitchen Display System board summary grouped by status & station."""
    permission_classes = [permissions.IsAuthenticated, IsKitchenStaff]

    def get(self, request):
        qs = get_kot_tickets_for_user(
            request.user,
            station=request.query_params.get("station"),
            property_id=request.query_params.get("propertyId"),
        )
        status_counts = {
            row['status']: row['count']
            for row in qs.values('status').annotate(count=Count('id'))
        }
        active_tickets = qs.exclude(status__in=['completed', 'cancelled'])[:100]
        return Response({
            "counts": status_counts,
            "activeTickets": [KitchenService.serialize_ticket(t) for t in active_tickets],
        })


class KOTOrdersView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsKitchenStaff]

    def get(self, request, pk=None):
        qs = get_kot_tickets_for_user(
            request.user,
            station=request.query_params.get("station"),
            status_filter=request.query_params.get("status"),
            priority=request.query_params.get("priority"),
            property_id=request.query_params.get("propertyId"),
        )
        if pk:
            ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
            if not ticket:
                return Response({"error": "Order not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(KitchenService.serialize_ticket(ticket))
        return Response([KitchenService.serialize_ticket(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        _, serialized = KitchenService.create_kot(org, request.user, request.data, request=request)
        return Response(serialized, status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = KOTTicket.objects.for_user(request.user).select_related('station', 'order', 'property')
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Order not found"}, status=status.HTTP_404_NOT_FOUND)
        _, serialized = KitchenService.transition_ticket_status(
            ticket,
            new_status=request.data.get("status"),
            priority=request.data.get("priority"),
            actor=request.user,
        )
        return Response(serialized)


class KOTOrderItemStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsKitchenStaff]

    def patch(self, request, pk=None, item_id=None):
        qs = KOTTicket.objects.for_user(request.user)
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        _, serialized = KitchenService.update_item_status(
            ticket,
            item_id=item_id,
            new_status=request.data.get("status", "ready"),
            actor=request.user,
        )
        return Response({"success": True, "ticket": serialized})


class CancelKOTOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsKitchenStaff]

    def post(self, request, pk=None):
        qs = KOTTicket.objects.for_user(request.user)
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Order not found"}, status=status.HTTP_404_NOT_FOUND)
        _, serialized = KitchenService.cancel_ticket(
            ticket,
            reason=request.data.get("reason", "Cancelled by kitchen"),
            actor=request.user,
        )
        return Response({"message": f"KOT {ticket.ticket_number} cancelled.", "cancelledOrder": serialized})


class KOTEventsReplayView(APIView):
    """Reconnect recovery endpoint: returns durable OperationalEvents after a given sequence number."""
    permission_classes = [permissions.IsAuthenticated, IsKitchenStaff]

    def get(self, request):
        since = int(request.query_params.get("since", 0))
        channel = request.query_params.get("channel", "kot")
        events = get_operational_events_since(
            request.user,
            channel=channel,
            since=since,
            property_id=request.query_params.get("propertyId"),
        )
        return Response([OperationalEventService.serialize_event(e) for e in events])
