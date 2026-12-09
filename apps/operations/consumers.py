import logging
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import AccessToken

logger = logging.getLogger(__name__)

_SAFE_CHANNEL_RE = re.compile(r'^[a-z0-9_\-]+$')

EXECUTIVE_WS_ROLES = frozenset({
    'SUPER_ADMIN',
    'ORG_ADMIN',
    'CEO',
    'PRESIDENT',
    'VICE_PRESIDENT',
    'OPERATIONS_DIRECTOR',
    'ACCOUNTANT',
    'SHAREHOLDER',
})

CHANNEL_RESOURCE_MAP = {
    'dining': 'dining',
    'kot': 'kitchen',
    'housekeeping': 'housekeeping',
    'maintenance': 'maintenance',
    'transport': 'transport',
    'security': 'security',
    'inventory': 'inventory',
    'spa': 'spa',
    'events': 'events',
    'frontdesk': 'frontoffice',
    'room_status': 'rooms',
    'executive': 'corporate',
    'notifications': None,
}


class HMOSGatewayConsumer(AsyncJsonWebsocketConsumer):
    """
    Unified Real-time Gateway WebSocket Consumer.
    Handles real-time events for dining POS, kitchen KOT/KDS, room status,
    front office, housekeeping, maintenance, transport, security, inventory,
    spa/events, notifications, and executive dashboard updates.

    SECURITY:
    - Validates JWT via Authorization header, HttpOnly cookie, Sec-WebSocket-Protocol,
      or (when WS_ALLOW_QUERY_TOKEN=True) query parameter without logging token values.
    - Enforces user.is_active, token_version revocation, and organization.is_active.
    - Authorizes every group subscription against organization, property, and role scopes.
    """

    PROPERTY_SCOPED_PREFIXES = (
        'notifications_property_',
        'room_status_',
        'housekeeping_',
        'maintenance_',
        'transport_',
        'frontdesk_',
        'inventory_',
        'property_',
        'security_',
        'dining_',
        'events_',
        'kot_',
        'spa_',
    )

    ALLOWED_GROUP_PREFIXES = PROPERTY_SCOPED_PREFIXES + (
        'notifications_user_',
        'notifications_',
        'executive_',
    )

    @staticmethod
    def _parse_cookies(cookie_header: str) -> dict:
        cookies = {}
        for part in (cookie_header or '').split(';'):
            if '=' in part:
                k, v = part.split('=', 1)
                cookies[k.strip()] = v.strip()
        return cookies

    def _extract_auth_token(self):
        """
        Extract JWT token in security preference order:
        1. Authorization: Bearer <token> header
        2. HttpOnly 'access_token' cookie
        3. Sec-WebSocket-Protocol subprotocol ('bearer.<token>')
        4. Query parameter ?token=<token> (only if WS_ALLOW_QUERY_TOKEN=True)
        Returns (token, accepted_subprotocol, via_query_string)
        """
        headers = dict(self.scope.get('headers', []))
        auth_header = headers.get(b'authorization', b'').decode(errors='ignore')
        if auth_header.startswith('Bearer '):
            tok = auth_header[7:].strip()
            if tok:
                return tok, None, False

        scope_cookies = self.scope.get('cookies')
        if isinstance(scope_cookies, dict) and scope_cookies.get('access_token'):
            return scope_cookies['access_token'], None, False

        raw_cookie = headers.get(b'cookie', b'').decode(errors='ignore')
        parsed_cookies = self._parse_cookies(raw_cookie)
        if parsed_cookies.get('access_token'):
            return parsed_cookies['access_token'], None, False

        for proto in self.scope.get('subprotocols', []) or []:
            if isinstance(proto, str) and proto.startswith('bearer.'):
                tok = proto.split('.', 1)[1].strip()
                if tok:
                    return tok, proto, False

        query_string = self.scope.get('query_string', b'').decode(errors='ignore')
        query_params = parse_qs(query_string)
        query_token = query_params.get('token', [None])[0]
        if query_token:
            if not getattr(settings, 'WS_ALLOW_QUERY_TOKEN', True):
                logger.warning("WebSocket connection rejected: query string token disabled by policy")
                return None, None, True
            logger.warning(
                "WebSocket connected using query string token; prefer HttpOnly cookie or Authorization header."
            )
            return query_token, None, True

        return None, None, False

    async def connect(self):
        token, subprotocol, _ = self._extract_auth_token()

        if not token:
            logger.warning("WebSocket connection rejected: missing or disallowed credentials from %s", self.scope.get('client'))
            await self.close(code=4001)
            return

        user = await self._authenticate_token(token)
        if not user:
            logger.warning("WebSocket connection rejected: invalid or revoked token from %s", self.scope.get('client'))
            await self.close(code=4001)
            return

        if not user.organization or not user.organization.is_active:
            logger.warning("WebSocket connection rejected: user=%s has missing or inactive organization", user.id)
            await self.close(code=4003)
            return

        self.scope['user'] = user
        self.user = user
        self.organization = user.organization
        self.allowed_properties = await self._get_user_properties(user)

        await self.accept(subprotocol=subprotocol)

        self.subscribed_groups = set()

        # Org-wide alert group (receives ONLY org-level notifications where property=None)
        org_group = f"notifications_{self.organization.id}"
        await self.channel_layer.group_add(org_group, self.channel_name)
        self.subscribed_groups.add(org_group)

        # User-specific notification group
        user_group = f"notifications_user_{user.id}"
        await self.channel_layer.group_add(user_group, self.channel_name)
        self.subscribed_groups.add(user_group)

        # Property-scoped notification groups strictly for authorized properties
        for pid in self.allowed_properties:
            prop_notif_group = f"notifications_property_{pid}"
            await self.channel_layer.group_add(prop_notif_group, self.channel_name)
            self.subscribed_groups.add(prop_notif_group)

        await self.send_json({
            "channel": "system",
            "payload": {
                "status": "connected",
                "message": "HMOS Real-time Gateway Connected",
                "organization_id": str(self.organization.id),
                "organization_name": self.organization.name,
                "authorized_properties": list(self.allowed_properties),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        })
        logger.info("WebSocket client connected: user=%s org=%s", user.id, self.organization.id)

    async def disconnect(self, close_code):
        if hasattr(self, 'subscribed_groups'):
            for group in list(self.subscribed_groups):
                await self.channel_layer.group_discard(group, self.channel_name)
        logger.info("WebSocket client disconnected: user=%s code=%s", getattr(getattr(self, 'user', None), 'id', None), close_code)

    async def receive_json(self, content, **kwargs):
        """
        Handle incoming WebSocket messages:
        - {"action": "subscribe", "channel": "kot_{property_id}"}
        - {"action": "unsubscribe", "channel": "kot_{property_id}"}
        - {"action": "ack", "eventId": "<uuid>"}
        - {"action": "replay", "channel": "kot", "since": 0, "propertyId": "..."}
        - {"action": "ping"} / {"type": "ping"}
        """
        if not isinstance(content, dict):
            return

        action = content.get('action')
        target_channel = str(content.get('channel', '') or '').strip()

        if action == 'subscribe' and target_channel:
            if not await self._authorize_subscription(target_channel):
                await self.send_json({
                    "channel": "system",
                    "payload": {"status": "forbidden", "target": target_channel, "error": "Not authorized for this channel"},
                })
                return

            group_name = target_channel.replace('-', '_')
            await self.channel_layer.group_add(group_name, self.channel_name)
            self.subscribed_groups.add(group_name)
            await self.send_json({
                "channel": "system",
                "payload": {"status": "subscribed", "target": target_channel},
            })
            return

        if action == 'unsubscribe' and target_channel:
            group_name = target_channel.replace('-', '_')
            await self.channel_layer.group_discard(group_name, self.channel_name)
            self.subscribed_groups.discard(group_name)
            await self.send_json({
                "channel": "system",
                "payload": {"status": "unsubscribed", "target": target_channel},
            })
            return

        if action == 'ack':
            event_id = content.get('eventId') or content.get('event_id')
            acked = await self._acknowledge_event(event_id)
            await self.send_json({
                "channel": "system",
                "payload": {
                    "status": "acked" if acked else "not_found",
                    "eventId": str(event_id) if event_id else None,
                },
            })
            return

        if action == 'replay':
            since = content.get('since', 0)
            req_channel = content.get('channel', 'kot')
            prop_id = content.get('propertyId')
            events = await self._replay_events(req_channel, since=since, property_id=prop_id)
            if events is None:
                await self.send_json({
                    "channel": "system",
                    "payload": {"status": "forbidden", "target": req_channel, "error": "Not authorized for channel replay"},
                })
                return
            await self.send_json({
                "channel": req_channel,
                "payload": {"status": "replay", "events": events},
            })
            return

        if content.get('type') == 'ping' or action == 'ping':
            await self.send_json({
                "channel": "system",
                "payload": {"type": "pong", "timestamp": datetime.now(timezone.utc).isoformat()},
            })
            return

        await self.send_json({
            "channel": "system",
            "payload": {"status": "error", "error": "Direct broadcast not allowed. Use HTTP API for operations."},
        })

    @database_sync_to_async
    def _authenticate_token(self, token):
        """Validate JWT AccessToken including active user and token_version revocation checks."""
        from apps.accounts.models import User
        try:
            access_token = AccessToken(token)
            user_id = access_token.get('user_id')
            if not user_id:
                return None
            user = User.objects.select_related('organization').get(id=user_id, is_active=True)
            tok_version = access_token.get('token_version')
            if tok_version is not None and int(tok_version) != int(getattr(user, 'token_version', 1)):
                return None
            return user
        except (InvalidToken, TokenError, User.DoesNotExist, ValueError, TypeError):
            return None

    @database_sync_to_async
    def _get_user_properties(self, user):
        """Get authorized property ID strings for the user within their organization."""
        from apps.properties.models import Property
        from common.tenancy.access import get_authorized_property_ids

        if not getattr(user, 'organization', None):
            return []

        qs = Property.all_objects.filter(organization=user.organization, is_active=True)
        allowed_ids = get_authorized_property_ids(user, user.organization)
        if allowed_ids is not None:
            if not allowed_ids:
                return []
            qs = qs.filter(id__in=allowed_ids)
        return [str(pid) for pid in qs.values_list('id', flat=True)]

    @database_sync_to_async
    def _acknowledge_event(self, event_id):
        from apps.operations.services.events import OperationalEventService
        if not event_id:
            return False
        ev = OperationalEventService.acknowledge_event(event_id, self.organization, user=self.user)
        return ev is not None

    @database_sync_to_async
    def _replay_events(self, channel: str, since=0, property_id=None):
        from apps.operations.selectors.kitchen import get_authorized_operational_events_since
        from apps.operations.services.events import OperationalEventService
        from common.permissions.policy import evaluate_policy

        if not user_can_access_channel_replay(
            self.user, channel, lambda u, r, action='read': evaluate_policy(u, r, method='GET')
        ):
            return None

        try:
            since_seq = max(0, int(since or 0))
        except (ValueError, TypeError):
            since_seq = 0

        events = get_authorized_operational_events_since(
            self.user,
            channel=channel,
            since=since_seq,
            property_id=property_id,
        )
        return [OperationalEventService.serialize_event(ev) for ev in events]

    @database_sync_to_async
    def _audit_ws_denial(self, channel):
        from common.auditing import emit_audit_event
        emit_audit_event(
            action='WS_SUBSCRIPTION_DENIED',
            actor=getattr(self, 'user', None),
            organization=getattr(self, 'organization', None),
            resource_type='WebSocketChannel',
            resource_id=channel,
            metadata={'channel': channel},
        )

    @staticmethod
    def _is_valid_uuid(val: str) -> bool:
        try:
            uuid.UUID(str(val))
            return True
        except (ValueError, TypeError):
            return False

    async def _authorize_subscription(self, channel):
        """Validate tenant, property, and role authorization for a requested WebSocket channel."""
        if not channel or len(channel) > 128 or not _SAFE_CHANNEL_RE.match(channel):
            await self._audit_ws_denial(channel or '')
            return False

        # Property-scoped channels
        for prefix in self.PROPERTY_SCOPED_PREFIXES:
            if channel.startswith(prefix):
                property_id_str = channel[len(prefix):].strip()
                is_ok = self._is_valid_uuid(property_id_str) and property_id_str in self.allowed_properties
                if not is_ok:
                    await self._audit_ws_denial(channel)
                return is_ok

        # Executive org channel: org membership + executive/management/shareholder role
        if channel.startswith('executive_'):
            org_id_str = channel[len('executive_'):].strip()
            role = getattr(self.user, 'role', '')
            is_ok = (
                self._is_valid_uuid(org_id_str)
                and str(self.organization.id) == org_id_str
                and (getattr(self.user, 'is_superuser', False) or role in EXECUTIVE_WS_ROLES)
            )
            if not is_ok:
                await self._audit_ws_denial(channel)
            return is_ok

        # User-specific personal notification channel
        if channel.startswith('notifications_user_'):
            user_id_str = channel[len('notifications_user_'):].strip()
            is_ok = self._is_valid_uuid(user_id_str) and str(self.user.id) == user_id_str
            if not is_ok:
                await self._audit_ws_denial(channel)
            return is_ok

        # Organization-level notifications allowed strictly for members of that org
        if channel.startswith('notifications_'):
            org_id_str = channel[len('notifications_'):].strip()
            is_ok = self._is_valid_uuid(org_id_str) and str(self.organization.id) == org_id_str
            if not is_ok:
                await self._audit_ws_denial(channel)
            return is_ok

        await self._audit_ws_denial(channel)
        return False

    async def broadcast_message(self, event):
        """Handler for messages dispatched to group via group_send."""
        await self.send_json({
            "channel": event.get("channel", "global"),
            "payload": event.get("payload", {}),
        })

    async def kot_order_fired(self, event):
        await self.send_json({"type": "KOT_ORDER_FIRED", "data": event.get("data", event.get("payload"))})

    async def kot_status_changed(self, event):
        await self.send_json({"type": "KOT_STATUS_CHANGED", "data": event.get("data", event.get("payload"))})

    async def room_status_changed(self, event):
        await self.send_json({"type": "ROOM_STATUS_CHANGED", "data": event.get("data", event.get("payload"))})

    async def guest_checked_in(self, event):
        await self.send_json({"type": "GUEST_CHECKED_IN", "data": event.get("data", event.get("payload"))})


def user_can_access_channel_replay(user, channel: str, policy_fn) -> bool:
    """Authorize generalized missed-event replay by channel resource policy."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    if channel == 'notifications':
        return bool(getattr(user, 'organization_id', None))
    if channel not in CHANNEL_RESOURCE_MAP:
        return False
    resource = CHANNEL_RESOURCE_MAP[channel]
    if resource is None:
        return True
    return policy_fn(user, resource, action='read')
