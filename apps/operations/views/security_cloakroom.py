"""Security Gate Log & Cloakroom views with visitor/guest PII protection."""
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from ..models import CloakroomTicket, SecurityGateLog
from ..permissions import IsCloakroomStaff, IsSecurityStaff
from ..selectors import get_cloakroom_tickets_for_user, get_gate_logs_for_user
from ..serializers import serialize_cloakroom_ticket, serialize_gate_log
from ..services import CloakroomService, SecurityGateService
from .helpers import _is_uuid, _require_org


class SecurityGateLogsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSecurityStaff]

    def get(self, request, pk=None):
        qs = get_gate_logs_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
        )
        if pk:
            entry = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(badge_number=pk).first()
            if not entry:
                return Response({"error": "Gate log not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, entry)
            return Response(serialize_gate_log(entry, viewer=request.user))
        return Response([serialize_gate_log(g, viewer=request.user) for g in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        entry = SecurityGateService.record_entry(org, request.user, request.data, request=request)
        return Response(serialize_gate_log(entry, viewer=request.user), status=status.HTTP_201_CREATED)


class SecurityGateExitView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSecurityStaff]

    def post(self, request, pk=None):
        qs = SecurityGateLog.objects.for_user(request.user)
        entry = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(badge_number=pk).first()
        if not entry:
            return Response({"error": "Gate log not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, entry)
        updated = SecurityGateService.record_exit(entry, actor=request.user, notes=request.data.get("notes"))
        return Response(serialize_gate_log(updated, viewer=request.user))


class CloakroomTicketsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsCloakroomStaff]

    def get(self, request, pk=None):
        qs = get_cloakroom_tickets_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
        )
        if pk:
            tkt = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
            if not tkt:
                return Response({"error": "Cloakroom ticket not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, tkt)
            return Response(serialize_cloakroom_ticket(tkt, viewer=request.user))
        return Response([serialize_cloakroom_ticket(t, viewer=request.user) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        ticket = CloakroomService.issue_ticket(org, request.user, request.data, request=request)
        return Response(serialize_cloakroom_ticket(ticket, viewer=request.user), status=status.HTTP_201_CREATED)


class CloakroomReleaseView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsCloakroomStaff]

    def post(self, request, pk=None):
        qs = CloakroomTicket.objects.for_user(request.user)
        tkt = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(ticket_number=pk).first()
        if not tkt:
            return Response({"error": "Cloakroom ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, tkt)
        updated = CloakroomService.release_ticket(tkt, actor=request.user, notes=request.data.get("notes"))
        return Response(serialize_cloakroom_ticket(updated, viewer=request.user))
