import json
import logging
from datetime import datetime, timezone
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.db import database_sync_to_async
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from urllib.parse import parse_qs

logger = logging.getLogger(__name__)


class HMOSGatewayConsumer(AsyncJsonWebsocketConsumer):
    """
    Unified Real-time Gateway WebSocket Consumer.
    Handles real-time events for front office, operations, KOT, housekeeping,
    and system-wide broadcast notifications.

    SECURITY: Requires valid JWT authentication. Validates tenant and property membership.
    Authorizes every group subscription. Prevents arbitrary group broadcasts.
    """

    # No default global groups - all groups must be explicitly authorized
    ALLOWED_GROUP_PREFIXES = [
        'property_',      # property_{property_id}
        'kot_',           # kot_{property_id}
        'housekeeping_',  # housekeeping_{property_id}
        'maintenance_',   # maintenance_{property_id}
        'frontdesk_',     # frontdesk_{property_id}
        'notifications_', # notifications_{user_id}
    ]

    async def connect(self):
        # Extract and validate token from query string
        query_string = self.scope.get('query_string', b'').decode()
        query_params = parse_qs(query_string)
        token = query_params.get('token', [None])[0]

        if not token:
            # Try to get from headers (for browsers that don't support query string auth)
            headers = dict(self.scope.get('headers', []))
            auth_header = headers.get(b'authorization', b'').decode()
            if auth_header.startswith('Bearer '):
                token = auth_header[7:]

        if not token:
            logger.warning(f"WebSocket connection rejected: No token provided from {self.scope.get('client')}")
            await self.close(code=4001)  # Unauthorized
            return

        # Validate JWT token
        user = await self._authenticate_token(token)
        if not user:
            logger.warning(f"WebSocket connection rejected: Invalid token from {self.scope.get('client')}")
            await self.close(code=4001)
            return

        # Verify user has organization
        if not user.organization:
            logger.warning(f"WebSocket connection rejected: User {user.id} has no organization")
            await self.close(code=4003)  # Forbidden - no org
            return

        # Store authenticated user and organization
        self.scope['user'] = user
        self.user = user
        self.organization = user.organization
        self.allowed_properties = await self._get_user_properties(user)

        # Accept connection
        await self.accept()

        # Initialize subscribed groups
        self.subscribed_groups = set()

        # Auto-subscribe to organization-level notification group
        org_group = f"notifications_{self.organization.id}"
        await self.channel_layer.group_add(org_group, self.channel_name)
        self.subscribed_groups.add(org_group)

        # Auto-subscribe to user-specific notification group
        user_group = f"notifications_user_{user.id}"
        await self.channel_layer.group_add(user_group, self.channel_name)
        self.subscribed_groups.add(user_group)

        # Send welcome payload
        await self.send_json({
            "channel": "system",
            "payload": {
                "status": "connected",
                "message": "HMOS Real-time Gateway Connected",
                "organization_id": str(self.organization.id),
                "organization_name": self.organization.name,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        })
        logger.info(f"WebSocket client connected: user={user.id}, org={self.organization.id}, channel={self.channel_name}")

    async def disconnect(self, close_code):
        # Leave all groups
        if hasattr(self, 'subscribed_groups'):
            for group in self.subscribed_groups:
                await self.channel_layer.group_discard(group, self.channel_name)
        logger.info(f"WebSocket client disconnected: user={getattr(self, 'user', None)}, code={close_code}")

    async def receive_json(self, content, **kwargs):
        """
        Handle incoming messages from client:
        Format: {"action": "subscribe", "channel": "property_{property_id}"} or {"channel": "...", "data": ...}
        All subscriptions are validated against user's allowed properties.
        """
        if not isinstance(content, dict):
            return

        action = content.get('action')
        target_channel = content.get('channel', '')
        data = content.get('data')

        # Handle subscription requests with authorization
        if action == 'subscribe' and target_channel:
            if not await self._authorize_subscription(target_channel):
                await self.send_json({
                    "channel": "system",
                    "payload": {"status": "forbidden", "target": target_channel, "error": "Not authorized for this channel"}
                })
                return

            group_name = target_channel.replace('-', '_')
            await self.channel_layer.group_add(group_name, self.channel_name)
            self.subscribed_groups.add(group_name)
            await self.send_json({
                "channel": "system",
                "payload": {"status": "subscribed", "target": target_channel}
            })
            return

        # Handle unsubscription
        if action == 'unsubscribe' and target_channel:
            group_name = target_channel.replace('-', '_')
            await self.channel_layer.group_discard(group_name, self.channel_name)
            self.subscribed_groups.discard(group_name)
            await self.send_json({
                "channel": "system",
                "payload": {"status": "unsubscribed", "target": target_channel}
            })
            return

        # Handle ping/keepalive
        if content.get('type') == 'ping' or action == 'ping':
            await self.send_json({
                "channel": "system",
                "payload": {"type": "pong", "timestamp": datetime.now(timezone.utc).isoformat()}
            })
            return

        # Reject unauthorized broadcasts - clients cannot broadcast to arbitrary groups
        await self.send_json({
            "channel": "system",
            "payload": {"status": "error", "error": "Direct broadcast not allowed. Use HTTP API for operations."}
        })

    @database_sync_to_async
    def _authenticate_token(self, token):
        """Validate JWT token and return user."""
        try:
            access_token = AccessToken(token)
            user_id = access_token.get('user_id')
            if not user_id:
                return None
            from apps.accounts.models import User
            user = User.objects.select_related('organization').get(id=user_id, is_active=True)
            return user
        except (InvalidToken, TokenError, User.DoesNotExist):
            return None

    @database_sync_to_async
    def _get_user_properties(self, user):
        """Get properties user has access to."""
        from apps.properties.models import Property
        if user.is_superuser or user.role == 'SUPER_ADMIN':
            return list(Property.objects.filter(organization=user.organization).values_list('id', flat=True))
        # For regular users, could add property-level permissions here
        return list(Property.objects.filter(organization=user.organization).values_list('id', flat=True))

    async def _authorize_subscription(self, channel):
        """Validate if user can subscribe to this channel."""
        # Check allowed prefixes
        allowed = False
        for prefix in self.ALLOWED_GROUP_PREFIXES:
            if channel.startswith(prefix):
                allowed = True
                break

        if not allowed:
            return False

        # For property-scoped channels, verify user has access to that property
        if channel.startswith('property_') or channel.startswith('kot_') or \
           channel.startswith('housekeeping_') or channel.startswith('maintenance_') or \
           channel.startswith('frontdesk_'):
            # Extract property ID from channel name
            try:
                # Format: prefix_{property_id}
                property_id_str = channel.split('_', 1)[1]
                property_id = int(property_id_str) if property_id_str.isdigit() else property_id_str
                # Check if user has access to this property
                return property_id in self.allowed_properties
            except (IndexError, ValueError):
                return False

        # For user notifications, verify it's their own
        if channel.startswith('notifications_user_'):
            try:
                user_id_str = channel.split('_', 2)[2]
                return str(self.user.id) == user_id_str
            except IndexError:
                return False

        # Organization-level notifications allowed for org members
        if channel.startswith('notifications_'):
            try:
                org_id_str = channel.split('_', 1)[1]
                return str(self.organization.id) == org_id_str
            except IndexError:
                return False

        return False

    async def broadcast_message(self, event):
        """
        Handler for messages dispatched to group via group_send
        """
        await self.send_json({
            "channel": event.get("channel", "global"),
            "payload": event.get("payload", {})
        })

    async def kot_order_fired(self, event):
        await self.send_json({"type": "KOT_ORDER_FIRED", "data": event.get("data", event.get("payload"))})

    async def kot_status_changed(self, event):
        await self.send_json({"type": "KOT_STATUS_CHANGED", "data": event.get("data", event.get("payload"))})

    async def room_status_changed(self, event):
        await self.send_json({"type": "ROOM_STATUS_CHANGED", "data": event.get("data", event.get("payload"))})

    async def guest_checked_in(self, event):
        await self.send_json({"type": "GUEST_CHECKED_IN", "data": event.get("data", event.get("payload"))})

