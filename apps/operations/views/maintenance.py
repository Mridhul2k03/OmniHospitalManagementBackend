"""Maintenance and engineering work order views."""
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from ..models import MaintenanceTicket
from ..permissions import IsMaintenanceStaff
from ..selectors import get_maintenance_tickets_for_user
from ..serializers import serialize_maintenance_ticket
from ..services import MaintenanceService
from .helpers import _is_uuid, _require_org


class MaintenanceTicketsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsMaintenanceStaff]

    def get(self, request, pk=None):
        qs = get_maintenance_tickets_for_user(
            request.user,
            status_filter=request.query_params.get("status"),
            priority=request.query_params.get("priority"),
            property_id=request.query_params.get("propertyId"),
            assigned_to_id=request.query_params.get("assignedToId"),
            room_id=request.query_params.get("roomId"),
        )
        if pk:
            ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
            if not ticket:
                return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, ticket)
            return Response(serialize_maintenance_ticket(ticket))
        return Response([serialize_maintenance_ticket(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        ticket = MaintenanceService.create_ticket(org, request.user, request.data, request=request)
        return Response(serialize_maintenance_ticket(ticket), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = MaintenanceTicket.objects.for_user(request.user)
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, ticket)
        updated = MaintenanceService.update_ticket(ticket, request.data, actor=request.user)
        return Response(serialize_maintenance_ticket(updated))


class AssignTechnicianView(APIView):
    """Supervisor/Front-Desk action endpoint to assign a maintenance technician and/or priority."""
    permission_classes = [permissions.IsAuthenticated, IsMaintenanceStaff]
    action = 'assign'

    def post(self, request, pk=None):
        qs = MaintenanceTicket.objects.for_user(request.user)
        ticket = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not ticket:
            return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, ticket)
        updated = MaintenanceService.assign_technician(
            ticket,
            technician_id=request.data.get("technicianId"),
            technician_name=request.data.get("technicianName", ""),
            priority=request.data.get("priority"),
            target_status=request.data.get("status"),
            actor=request.user,
        )
        return Response(serialize_maintenance_ticket(updated))
