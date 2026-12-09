"""Housekeeping and Lost & Found views."""
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from ..models import HousekeepingTask, LostAndFoundItem
from ..permissions import IsHousekeepingStaff
from ..selectors import get_housekeeping_tasks_for_user, get_lost_found_for_user
from ..serializers import serialize_housekeeping_task, serialize_lost_found
from ..services import HousekeepingService, LostAndFoundService
from .helpers import _is_uuid, _require_org


class HousekeepingTasksView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]

    def get(self, request, pk=None):
        qs = get_housekeeping_tasks_for_user(
            request.user,
            status_filter=request.query_params.get("status"),
            property_id=request.query_params.get("propertyId"),
            priority=request.query_params.get("priority"),
            assigned_to_id=request.query_params.get("assignedToId"),
            room_id=request.query_params.get("roomId"),
        )
        if pk:
            task = qs.filter(id=pk).first() if _is_uuid(pk) else None
            if not task:
                return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, task)
            return Response(serialize_housekeeping_task(task))
        return Response([serialize_housekeeping_task(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        task = HousekeepingService.create_task(org, request.user, request.data, request=request)
        return Response(serialize_housekeeping_task(task), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        task = HousekeepingTask.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not task:
            return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, task)
        updated = HousekeepingService.update_task_status(
            task,
            new_status=request.data.get("status"),
            notes=request.data.get("notes"),
            checklist=request.data.get("checklist"),
            priority=request.data.get("priority"),
            actor=request.user,
        )
        return Response(serialize_housekeeping_task(updated))


class HousekeepingTaskAssignView(APIView):
    """Supervisor/Front-Desk action endpoint to assign a housekeeping attendant to a task."""
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]
    action = 'assign'

    def post(self, request, pk=None):
        task = HousekeepingTask.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not task:
            return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, task)
        staff_id = request.data.get("assignedToId") or request.data.get("staffId") or request.data.get("userId")
        if not staff_id:
            return Response({"error": "assignedToId is required."}, status=status.HTTP_400_BAD_REQUEST)
        updated = HousekeepingService.assign_staff(
            task,
            staff_user_id=staff_id,
            priority=request.data.get("priority"),
            actor=request.user,
        )
        return Response(serialize_housekeeping_task(updated))


class HousekeepingChecklistView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]

    def post(self, request, pk=None):
        task = HousekeepingTask.objects.for_user(request.user).filter(id=pk).first() if _is_uuid(pk) else None
        if not task:
            return Response({"error": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, task)
        updated = HousekeepingService.update_task_status(
            task,
            new_status=request.data.get("status", "inspection"),
            checklist=request.data.get("checklist", {}),
            notes=request.data.get("notes"),
            actor=request.user,
        )
        return Response(serialize_housekeeping_task(updated))


class LostAndFoundView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]

    def get(self, request):
        qs = get_lost_found_for_user(
            request.user,
            status_filter=request.query_params.get("status"),
            property_id=request.query_params.get("propertyId"),
            category=request.query_params.get("category"),
        )
        return Response([serialize_lost_found(i) for i in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        item = LostAndFoundService.create_item(org, request.user, request.data, request=request)
        return Response(serialize_lost_found(item), status=status.HTTP_201_CREATED)


class LostAndFoundClaimView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsHousekeepingStaff]
    action = 'claim_lost_found'

    def post(self, request, pk=None):
        qs = LostAndFoundItem.objects.for_user(request.user)
        item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(item_id=pk).first()
        if not item:
            return Response({"error": "Lost and found item not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, item)
        updated = LostAndFoundService.claim_item(item, request.data, actor=request.user)
        return Response({
            "status": updated.status,
            "message": f"Article {updated.description} released to {updated.claimed_guest_name}.",
            "item": serialize_lost_found(updated),
        })
