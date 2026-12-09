"""Durable transactional outbox, PII payload sanitizer, and Channels broadcast service."""
import logging
import uuid
from typing import Any, Dict, Iterable, List, Optional
from django.db import connection, models, transaction
from django.utils import timezone

from apps.organizations.models import Organization
from common.context import get_current_request_id
from ..models import OperationalEvent

logger = logging.getLogger(__name__)

MAX_OUTBOX_RETRIES = 5

# Sensitive keys redacted recursively before persisting/broadcasting real-time events
_REDACT_EXACT_KEYS = frozenset({
    'password',
    'password_hash',
    'otp',
    'otp_code',
    'otp_hash',
    'verification_token',
    'token',
    'access_token',
    'refresh_token',
    'secret',
    'secret_key',
    'api_key',
    'authorization',
    'id_document',
    'id_document_number',
    'iddocumentnumber',
    'passport_number',
    'passportnumber',
    'ssn',
})

_MASK_PHONE_KEYS = frozenset({
    'visitorphone',
    'contactphone',
    'clientcontact',
    'phone_number',
    'driverphone',
})

_PROPERTY_DASHBOARD_CHANNELS = frozenset({
    'dining', 'kot', 'housekeeping', 'maintenance', 'frontdesk',
    'room_status', 'events', 'spa', 'transport',
})

_NOTIFICATION_ALERT_CHANNELS = frozenset({
    'notifications', 'housekeeping', 'maintenance', 'frontdesk', 'kot', 'room_status',
})


def _mask_contact(val: Any) -> str:
    text = str(val or '').strip()
    if len(text) <= 4:
        return '***' if text else ''
    return f"***{text[-4:]}"


def sanitize_event_payload(data: Any) -> Any:
    """Recursively redact secrets, tokens, OTPs, ID numbers, and raw phone numbers from event payloads."""
    if isinstance(data, dict):
        cleaned = {}
        for k, v in data.items():
            key_lower = str(k).lower()
            if key_lower in _REDACT_EXACT_KEYS or any(
                s in key_lower for s in ('password', 'secret', 'otp', 'token', 'passport')
            ):
                cleaned[k] = '[REDACTED]'
            elif key_lower in _MASK_PHONE_KEYS:
                cleaned[k] = _mask_contact(v)
            else:
                cleaned[k] = sanitize_event_payload(v)
        return cleaned
    if isinstance(data, list):
        return [sanitize_event_payload(item) for item in data]
    return data


class OperationalEventService:
    """
    Transactional outbox service for OMNI HMOS real-time operations:
    - Monotonic gapless sequence numbers per Organization
    - Idempotent emission & delivery
    - Recursive PII/secret payload sanitization
    - Post-commit WebSocket broadcasting with delivery tracking & retries
    """

    @staticmethod
    def serialize_event(event: OperationalEvent) -> Dict[str, Any]:
        return {
            "eventId": str(event.id),
            "eventVersion": event.event_version,
            "sequenceNumber": event.sequence_number,
            "organizationId": str(event.organization_id),
            "propertyId": str(event.property_id) if event.property_id else None,
            "channel": event.channel,
            "event": event.event_type,
            "entityType": event.entity_type,
            "entityId": event.entity_id,
            "occurredAt": (event.occurred_at or event.created_at).isoformat(),
            "createdAt": event.created_at.isoformat(),
            "correlationId": event.correlation_id or None,
            "deliveryStatus": event.delivery_status,
            "data": event.payload,
        }

    @classmethod
    def _resolve_target_groups(cls, event: OperationalEvent, target_user_id: Optional[str] = None) -> List[str]:
        groups: List[str] = []
        channel = (event.channel or '').strip()

        if channel == 'executive':
            groups.append(f"executive_{event.organization_id}")
            return groups

        if target_user_id:
            groups.append(f"notifications_user_{target_user_id}")

        if event.property_id:
            if channel:
                groups.append(f"{channel}_{event.property_id}")
            if channel in _PROPERTY_DASHBOARD_CHANNELS:
                groups.append(f"property_{event.property_id}")
            if channel in _NOTIFICATION_ALERT_CHANNELS:
                groups.append(f"notifications_property_{event.property_id}")
        else:
            # Only organization-wide events (no specific property) broadcast to org notifications
            if not target_user_id:
                groups.append(f"notifications_{event.organization_id}")

        # Deduplicate while preserving deterministic order
        seen = set()
        return [g for g in groups if not (g in seen or seen.add(g))]

    @classmethod
    def emit(
        cls,
        organization,
        channel,
        event_type,
        entity_type='',
        entity_id='',
        payload=None,
        property_obj=None,
        event_version: int = 1,
        idempotency_key: str = '',
        target_user_id: Optional[str] = None,
    ):
        if not organization:
            return None

        clean_idem = (str(idempotency_key).strip() if idempotency_key else '')[:128]
        sanitized_payload = sanitize_event_payload(payload or {})
        req_id = (get_current_request_id() or '')[:64]

        with transaction.atomic():
            if clean_idem:
                existing = OperationalEvent.all_objects.filter(
                    organization=organization,
                    idempotency_key=clean_idem,
                ).first()
                if existing:
                    return existing

            # Lock the organization row on DBs supporting FOR UPDATE (PostgreSQL) rather than MAX() aggregate
            if connection.features.has_select_for_update:
                Organization.objects.select_for_update().only('id').get(pk=organization.pk)
            last_seq = (
                OperationalEvent.all_objects
                .filter(organization=organization)
                .aggregate(max_seq=models.Max('sequence_number'))['max_seq']
                or 0
            )
            event = OperationalEvent.objects.create(
                organization=organization,
                property=property_obj,
                sequence_number=last_seq + 1,
                event_version=max(1, int(event_version or 1)),
                channel=channel,
                event_type=event_type,
                entity_type=entity_type,
                entity_id=str(entity_id) if entity_id else '',
                idempotency_key=clean_idem,
                correlation_id=req_id,
                occurred_at=timezone.now(),
                payload=sanitized_payload,
                delivery_status='PENDING',
            )

            ev_id = event.id
            tgt_uid = str(target_user_id) if target_user_id else None
            transaction.on_commit(lambda eid=ev_id, uid=tgt_uid: cls.deliver_event(eid, target_user_id=uid))
            return event

    @classmethod
    def deliver_event(cls, event_id, target_user_id: Optional[str] = None) -> bool:
        """
        Idempotent outbox dispatcher with attempt tracking & dead-letter protection.
        Safe to invoke both in post-commit callbacks and Celery retry workers.
        """
        event = (
            OperationalEvent.all_objects
            .select_related('organization', 'property')
            .filter(id=event_id)
            .first()
        )
        if not event:
            return False

        if event.delivery_status in ('BROADCAST', 'DELIVERED'):
            return True

        now = timezone.now()
        try:
            from asgiref.sync import async_to_sync
            from channels.layers import get_channel_layer

            channel_layer = get_channel_layer()
            if not channel_layer:
                raise RuntimeError("No Django Channels layer is configured.")

            serialized = cls.serialize_event(event)
            envelope = {
                "type": "broadcast.message",
                "channel": event.channel,
                "payload": serialized,
            }
            target_groups = cls._resolve_target_groups(event, target_user_id=target_user_id)
            for group_name in target_groups:
                async_to_sync(channel_layer.group_send)(group_name, envelope)

            OperationalEvent.all_objects.filter(pk=event.pk).update(
                delivery_status='BROADCAST',
                delivery_attempts=models.F('delivery_attempts') + 1,
                last_attempt_at=now,
                broadcast_at=now,
                last_error='',
                updated_at=now,
            )
            return True
        except Exception as exc:
            attempts = event.delivery_attempts + 1
            new_status = 'DEAD_LETTER' if attempts >= MAX_OUTBOX_RETRIES else 'FAILED'
            OperationalEvent.all_objects.filter(pk=event.pk).update(
                delivery_status=new_status,
                delivery_attempts=attempts,
                last_attempt_at=now,
                last_error=str(exc)[:1000],
                updated_at=now,
            )
            logger.warning(
                "Outbox delivery failed (event=%s status=%s attempt=%s): %s",
                event.id, new_status, attempts, exc,
            )
            return False

    @classmethod
    def acknowledge_event(cls, event_id, organization, user=None) -> Optional[OperationalEvent]:
        """Mark an outbox event as DELIVERED when acknowledged by an authorized WebSocket/HTTP client."""
        try:
            uid = uuid.UUID(str(event_id))
        except (ValueError, TypeError):
            return None

        qs = OperationalEvent.objects.for_user(user) if user else OperationalEvent.all_objects.filter(organization=organization)
        event = qs.filter(id=uid).first()
        if not event:
            return None

        if event.delivery_status != 'DELIVERED':
            event.delivery_status = 'DELIVERED'
            if not event.broadcast_at:
                event.broadcast_at = timezone.now()
            event.save(update_fields=['delivery_status', 'broadcast_at', 'updated_at'])
        return event

    @classmethod
    def retry_pending_events(cls, organization=None, limit: int = 100) -> Dict[str, int]:
        """Retry all PENDING/FAILED outbox events below the dead-letter retry cap."""
        qs = OperationalEvent.all_objects.filter(
            delivery_status__in=('PENDING', 'FAILED'),
            delivery_attempts__lt=MAX_OUTBOX_RETRIES,
        ).order_by('created_at')
        if organization is not None:
            qs = qs.filter(organization=organization)

        events: Iterable[OperationalEvent] = list(qs[:limit])
        succeeded = 0
        failed = 0
        for ev in events:
            if cls.deliver_event(ev.id):
                succeeded += 1
            else:
                failed += 1
        return {"processed": len(events), "succeeded": succeeded, "failed": failed}
