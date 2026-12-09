"""General Real-Time Event Recovery (replay) and Client Acknowledgement (ack) endpoints."""
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions.policy import evaluate_policy
from ..consumers import CHANNEL_RESOURCE_MAP, user_can_access_channel_replay
from ..selectors import get_authorized_operational_events_since
from ..services import OperationalEventService


class OperationalEventsReplayView(APIView):
    """
    Generalized reconnect recovery endpoint across all HMOS real-time domains:
    GET /api/v1/events/replay/?channel=<channel>&since=<seq>&propertyId=<uuid>
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        channel = str(request.query_params.get("channel", "") or "").strip().lower()
        if not channel:
            return Response({"error": "channel query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)

        def _policy_fn(u, resource, action='read'):
            return evaluate_policy(u, resource, method='GET')

        if channel == 'all':
            allowed_channels = [
                ch for ch in CHANNEL_RESOURCE_MAP
                if user_can_access_channel_replay(request.user, ch, _policy_fn)
            ]
            if not allowed_channels:
                return Response({"error": "Not authorized for event replay."}, status=status.HTTP_403_FORBIDDEN)
        elif not user_can_access_channel_replay(request.user, channel, _policy_fn):
            return Response(
                {"error": f"Not authorized to replay events for channel '{channel}'."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            since = max(0, int(request.query_params.get("since", 0) or 0))
        except (ValueError, TypeError):
            return Response({"error": "since must be a non-negative integer."}, status=status.HTTP_400_BAD_REQUEST)

        events = get_authorized_operational_events_since(
            request.user,
            channel='all' if channel == 'all' else channel,
            since=since,
            property_id=request.query_params.get("propertyId"),
        )
        if channel == 'all':
            allowed_set = set(allowed_channels)
            events = [ev for ev in events if ev.channel in allowed_set]

        return Response([OperationalEventService.serialize_event(e) for e in events])


class OperationalEventAckView(APIView):
    """
    Client delivery receipt endpoint marking an outbox event DELIVERED:
    POST /api/v1/events/ack/ {"eventId": "<uuid>"}
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        event_id = request.data.get("eventId") or request.data.get("event_id")
        if not event_id:
            return Response({"error": "eventId is required."}, status=status.HTTP_400_BAD_REQUEST)

        ev = OperationalEventService.acknowledge_event(
            event_id,
            organization=getattr(request.user, 'organization', None),
            user=request.user,
        )
        if not ev:
            return Response({"error": "Operational event not found."}, status=status.HTTP_404_NOT_FOUND)

        return Response({
            "success": True,
            "eventId": str(ev.id),
            "deliveryStatus": ev.delivery_status,
        })
