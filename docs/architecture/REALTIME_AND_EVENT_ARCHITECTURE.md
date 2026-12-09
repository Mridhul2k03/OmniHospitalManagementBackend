# Real-Time Communication & Event Architecture (Segment 11)

This document defines the production real-time messaging, transactional outbox, WebSocket gateway protocol, Celery task isolation, and missed-event recovery architecture for OMNI HMOS.

---

## 1. Infrastructure Stack

| Component | Development / Testing | Production | Enforcement |
| :--- | :--- | :--- | :--- |
| **ASGI Server** | Daphne (`daphne`) | Daphne behind HTTPS reverse proxy | `AllowedHostsOriginValidator` + `AuthMiddlewareStack` in `config/asgi.py` |
| **Channel Layer** | `InMemoryChannelLayer` (dev/test) | `channels_redis.core.RedisChannelLayer` (`REDIS_URL`) | `production.py` raises `ImproperlyConfigured` if `REDIS_URL` is unset or non-Redis |
| **Cache** | Django local cache (dev/test) | `django.core.cache.backends.redis.RedisCache` (`REDIS_URL`) | `validate_production_environment` warns on `LocMemCache` or `InMemoryChannelLayer` |
| **Background Queue** | `CELERY_TASK_ALWAYS_EAGER=True` (testing) | Celery + Redis broker (`CELERY_BROKER_URL`) with `acks_late=True` | `validate_production_environment` checks `CELERY_BROKER_URL` and `CELERY_TASK_ALWAYS_EAGER=False` |

---

## 2. Transactional Outbox & Delivery Lifecycle

All operational mutations write domain changes and persist an `OperationalEvent` inside the **same `transaction.atomic()` block**. Broadcasting executes strictly inside `transaction.on_commit(...)` so rolled-back transactions never leak phantom events.

```mermaid
sequenceDiagram
    participant API as Service Layer (Atomic TX)
    participant Org as Organization Row Lock
    participant Outbox as OperationalEvent Outbox
    participant Broker as Redis Channel Layer
    participant WS as HMOSGatewayConsumer
    participant Client as Connected Client
    participant Celery as Celery Retry Worker

    API->>Org: SELECT ... FOR UPDATE (monotonic sequence lock)
    API->>Outbox: INSERT OperationalEvent (status=PENDING, sanitized payload)
    Note over API,Outbox: Transaction commits (rolled-back TX drops event cleanly)
    API->>Broker: on_commit -> deliver_event(eventId)
    alt Channel Layer Healthy
        Broker->>WS: group_send(channel_propertyId)
        WS->>Client: JSON Event Envelope
        API->>Outbox: UPDATE delivery_status=BROADCAST, broadcast_at=now
        Client->>API: POST /api/v1/events/ack/ or WS action=ack
        API->>Outbox: UPDATE delivery_status=DELIVERED
    else Transient Redis / Layer Failure
        API->>Outbox: UPDATE delivery_status=FAILED, delivery_attempts+=1
        Celery->>Outbox: retry_pending_outbox_events_task (per-org tenant_task_context)
        Note over Celery,Outbox: Transitions to DEAD_LETTER after 5 failed attempts
    end
```

### Event Envelope Schema (`v1`)

```json
{
  "channel": "kot",
  "payload": {
    "eventId": "uuid",
    "eventVersion": 1,
    "sequenceNumber": 42,
    "organizationId": "uuid",
    "propertyId": "uuid-or-null",
    "channel": "kot",
    "event": "KOT_ORDER_FIRED",
    "entityType": "KOTTicket",
    "entityId": "uuid",
    "occurredAt": "2026-12-09T14:30:00+00:00",
    "createdAt": "2026-12-09T14:30:00+00:00",
    "correlationId": "request-uuid-or-null",
    "deliveryStatus": "BROADCAST",
    "data": {}
  }
}
```

### Real-Time Domains & Channel Groups

- **Restaurant POS**: `dining_{propertyId}`, `property_{propertyId}`
- **Kitchen KOT / KDS**: `kot_{propertyId}`, `property_{propertyId}`, `notifications_property_{propertyId}`
- **Room Status**: `room_status_{propertyId}`, `property_{propertyId}`, `notifications_property_{propertyId}`
- **Front Office**: `frontdesk_{propertyId}`, `property_{propertyId}`, `notifications_property_{propertyId}`
- **Housekeeping & Maintenance**: `housekeeping_{propertyId}`, `maintenance_{propertyId}`, `property_{propertyId}`, `notifications_property_{propertyId}`
- **Transport / Security / Inventory / Spa / Events**: `{domain}_{propertyId}` (and `property_{propertyId}` where applicable)
- **Notifications**:
  - `notifications_user_{userId}` (user-targeted alerts)
  - `notifications_property_{propertyId}` (auto-subscribed strictly for user's authorized properties)
  - `notifications_{organizationId}` (organization-wide broadcasts where `property=None` only — property events never leak across sibling properties via the org group)
- **Executive Dashboard**: `executive_{organizationId}` (restricted to `SUPER_ADMIN`, `ORG_ADMIN`, `CEO`, `PRESIDENT`, `VICE_PRESIDENT`, `OPERATIONS_DIRECTOR`, `ACCOUNTANT`, `SHAREHOLDER`)

---

## 3. WebSocket Security & Token Handling

1. **Origin Validation**: ASGI wraps WebSockets with `AllowedHostsOriginValidator`.
2. **Token Extraction Priority** (`HMOSGatewayConsumer._extract_auth_token`):
   1. `Authorization: Bearer <jwt>` header
   2. `access_token` HttpOnly cookie
   3. `Sec-WebSocket-Protocol: bearer.<jwt>` subprotocol
   4. `?token=<jwt>` query parameter — **disabled when `WS_ALLOW_QUERY_TOKEN=False`** (default `False` in `config.settings.production`) to prevent JWT exposure in proxy/server access logs and browser history. Token values are never logged.
3. **Revocation & Tenant Enforcement**: `_authenticate_token` verifies JWT validity, `User.is_active=True`, `token_version` matching (immediately blocking revoked sessions after password reset/logout), and active `Organization` status (`is_active=True`).
4. **Payload Sanitization**: `sanitize_event_payload()` recursively redacts secret keys (`password`, `otp`, `token`, `secret`, `id_document_number`, `passport_number`, `ssn`) and masks raw phone fields before persisting or broadcasting.

---

## 4. WebSocket Client Protocol & Missed-Event Recovery

| Channel / Endpoint | Direction | Payload / Query | Purpose |
| :--- | :--- | :--- | :--- |
| `/ws/` or `/ws/<channel>/` | WS | `{"action": "subscribe", "channel": "kot_<propId>"}` | Subscribe after property & role authorization |
| `/ws/` or `/ws/<channel>/` | WS | `{"action": "unsubscribe", "channel": "kot_<propId>"}` | Leave group cleanly |
| `/ws/` or `/ws/<channel>/` | WS | `{"action": "ack", "eventId": "<uuid>"}` | Mark event `DELIVERED` |
| `/ws/` or `/ws/<channel>/` | WS | `{"action": "replay", "channel": "kot", "since": 10}` | Recover missed events in-band |
| `/ws/` or `/ws/<channel>/` | WS | `{"action": "ping"}` | Keepalive -> `{"type": "pong"}` |
| `GET /api/v1/events/replay/` | HTTP | `?channel=<domain\|all>&since=<seq>&propertyId=<uuid>` | Resource-RBAC & property-scoped missed event replay |
| `GET /api/v1/kot/events/` | HTTP | `?since=<seq>&channel=kot&propertyId=<uuid>` | Legacy KDS reconnect recovery endpoint |
| `POST /api/v1/events/ack/` | HTTP | `{"eventId": "<uuid>"}` | Mark outbox event `DELIVERED` |

---

## 5. Celery Tenant Isolation

All outbox Celery tasks (`deliver_operational_event_task`, `retry_pending_outbox_events_task`, `emit_executive_kpi_snapshot_task` in `apps/operations/tasks.py`) execute exclusively inside `common.tenancy.tasks.tenant_task_context(organization_id, property_id=...)`, which fails closed on missing/inactive tenants and clears `ContextVar` state in `finally`.
