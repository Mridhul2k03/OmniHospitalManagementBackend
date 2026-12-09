"""OTA Channel configuration and Human Resources attendance/reporting API views."""
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from common.permissions.base import HasResourcePermission, IsShareholderReadOnly
from ..models import OTAChannel, StaffAttendance
from ..selectors import (
    get_channel_mappings_for_user,
    get_ota_channels_for_user,
    get_staff_attendance_for_user,
)
from ..serializers import (
    serialize_channel_mapping,
    serialize_ota_channel,
    serialize_staff_attendance,
)
from ..services import ChannelConfigurationService, HRService
from .helpers import _is_uuid, _require_org


class ChannelsListView(APIView):
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('channels'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        qs = get_ota_channels_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            enabled_only=str(request.query_params.get("enabledOnly", "")).lower() in ("1", "true"),
        )
        if pk:
            ch = qs.filter(id=pk).first() if _is_uuid(pk) else None
            if not ch:
                return Response({"error": "Channel connection not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_ota_channel(ch))
        return Response([serialize_ota_channel(c) for c in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        ch = ChannelConfigurationService.create_channel(org, request.user, request.data, request=request)
        return Response(serialize_ota_channel(ch), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        target_id = pk or request.data.get("id")
        ch = OTAChannel.objects.for_user(request.user).filter(id=target_id).first() if _is_uuid(target_id) else None
        if not ch:
            return Response({"error": "Channel connection not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, ch)
        updated = ChannelConfigurationService.update_channel(ch, request.data)
        return Response(serialize_ota_channel(updated))


class ChannelsSyncView(APIView):
    """
    Triggers verified external OTA synchronization.
    Raises HTTP 501 EXTERNAL_INTEGRATION_NOT_CONFIGURED rather than simulating external OTA sync.
    """
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('channels'), IsShareholderReadOnly]

    def post(self, request):
        ChannelConfigurationService.trigger_external_sync(
            request.user,
            property_id=request.data.get("propertyId"),
        )
        return Response({"success": True, "channels": []})


class ChannelMappingsView(APIView):
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('channels'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        qs = get_channel_mappings_for_user(
            request.user,
            channel_id=pk if (pk and _is_uuid(pk)) else None,
            property_id=request.query_params.get("propertyId"),
        )
        return Response([serialize_channel_mapping(m) for m in qs])

    def post(self, request, pk=None):
        org, err = _require_org(request)
        if err:
            return err
        mapping = ChannelConfigurationService.create_mapping(
            org,
            request.user,
            channel_id=pk,
            data=request.data,
            request=request,
        )
        return Response(serialize_channel_mapping(mapping), status=status.HTTP_201_CREATED)


class HRStaffView(APIView):
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('hr'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        qs = get_staff_attendance_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            department=request.query_params.get("department"),
            status_filter=request.query_params.get("status"),
            attendance_date=request.query_params.get("attendanceDate"),
        )
        if pk:
            rec = qs.filter(id=pk).first() if _is_uuid(pk) else None
            if not rec:
                return Response({"error": "Staff attendance record not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_staff_attendance(rec, viewer=request.user))
        return Response([serialize_staff_attendance(s, viewer=request.user) for s in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        record = HRService.record_attendance(org, request.user, request.data, request=request)
        return Response(serialize_staff_attendance(record, viewer=request.user), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        target_id = pk or request.data.get("id")
        s = StaffAttendance.objects.for_user(request.user).filter(id=target_id).first() if _is_uuid(target_id) else None
        if not s:
            return Response({"error": "Staff employee not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, s)
        updated = HRService.update_attendance(s, request.data, actor=request.user)
        return Response(serialize_staff_attendance(updated, viewer=request.user))


class HRAttendanceReportView(APIView):
    """Authorized HR attendance summary report endpoint (excludes Shareholders & non-HR staff)."""
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('hr'), IsShareholderReadOnly]
    action = 'report'

    def get(self, request):
        report = HRService.build_attendance_report(
            request.user,
            property_id=request.query_params.get("propertyId"),
            department=request.query_params.get("department"),
            attendance_date=request.query_params.get("attendanceDate"),
        )
        return Response(report)
