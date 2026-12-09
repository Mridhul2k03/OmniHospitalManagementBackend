# OMNI HMOS — API Standardization & Frontend Integration Contracts (Segment 13)

> [!NOTE]
> All JSON payloads, UUIDs, emails, and tokens in this document are **illustrative documentation examples** of the API contract, not live database records or real credentials.

## 1. API Standardization Summary (`/api/v1/`)

- **Base URL**: `/api/v1/` (preserved across all endpoints; OpenAPI 3.0 schema at `/api/schema/`, Swagger UI at `/api/schema/swagger-ui/`, ReDoc at `/api/schema/redoc/`, static artifact `schema.yml`).
- **Authentication**: Dual-mode `CookieOrBearerJWTAuthentication` supporting `Authorization: Bearer <access_token>` and `HttpOnly` `access_token` / `refresh_token` cookies (with `X-CSRFToken` required on cookie-authenticated unsafe HTTP methods).
- **Tenant & Property Headers**: `X-Tenant-ID` (Organization UUID or code) and `X-Property-ID` (Property UUID), plus `X-Correlation-ID` (echoed in response headers and `meta.request_id`). Both headers are strictly validated against the user’s authorized organization and assigned properties.
- **Pagination (`StandardResultsSetPagination`)**: `?page=<n>&page_size=<1..100>` returning `{ "success": true, "data": [...], "results": [...], "meta": { "count", "total_pages", "current_page", "page_size", "next", "previous", "request_id" } }` on standard `ModelViewSet` endpoints. Legacy operational `APIView` endpoints preserve unpaginated arrays for backward frontend compatibility.
- **Filtering, Searching, Ordering**: Enabled via `DjangoFilterBackend`, `SearchFilter` (`?search=`), and `OrderingFilter` (`?ordering=`), plus domain query parameters (`?propertyId=`, `?status=`, `?since=`).
- **Date/Time & Monetary Conventions**: ISO-8601 dates (`YYYY-MM-DD`) and UTC datetimes (`YYYY-MM-DDTHH:MM:SS+00:00`); monetary amounts persisted as `Decimal` (`max_digits` 10–12, 2 decimal places) with `ROUND_HALF_UP` currency quantization.
- **Field Casing Conventions (Backward Compatible)**: Core PMS, billing, corporate governance, and platform admin endpoints preserve `snake_case` JSON keys; operations ERP, dynamic pricing, and loyalty endpoints preserve `camelCase` JSON keys.
- **Standard Error Envelope**:

```json
{
  "success": false,
  "error": {
    "code": "VALIDATION_ERROR | AUTHENTICATION_FAILED | PERMISSION_DENIED | NOT_FOUND | CONCURRENCY_CONFLICT | RATE_LIMITED | INTERNAL_SERVER_ERROR",
    "message": "Human-readable error summary",
    "details": {}
  },
  "meta": {
    "request_id": "00000000-0000-0000-0000-000000000000",
    "timestamp": "2026-12-09T00:00:00+00:00"
  }
}
```

### Standard HTTP Status Codes
- `200 OK`: Successful retrieval, transition, report, or PDF/CSV download
- `201 Created`: Resource or transaction created
- `400 Bad Request`: Validation error (`VALIDATION_ERROR`)
- `401 Unauthorized`: Missing, invalid, or revoked JWT (`AUTHENTICATION_FAILED`)
- `403 Forbidden`: RBAC, property scope, tenant isolation, or subscription entitlement block (`PERMISSION_DENIED`)
- `404 Not Found`: Missing resource or out-of-scope tenant/property record (`NOT_FOUND`)
- `405 Method Not Allowed`: Immutable financial mutation rejected (`POST`/`PUT`/`PATCH`/`DELETE` blocked)
- `409 Conflict`: Concurrency/inventory lock conflict (`CONCURRENCY_CONFLICT`)
- `429 Too Many Requests`: OTP resend cooldown or attempt limit (`RATE_LIMITED`)
- `501 Not Implemented`: Unconfigured external integration adapter (e.g., `/api/v1/channels/sync/`)

## 2. Frontend Route, Module & Permission Mapping

### Subscription Tier Modules (`GET /api/v1/auth/me/` & `GET /api/v1/auth/permissions/`)

- **STARTER** (10 modules): `pms, frontoffice, rooms, reservations, availability, guests, billing, payments, housekeeping, maintenance`
- **PROFESSIONAL** (19 modules): `pms, frontoffice, rooms, reservations, availability, guests, billing, payments, housekeeping, maintenance, dining, kot, inventory, transport, spa, security, cloakroom, loyalty, channels`
- **ENTERPRISE** (24 modules): `pms, frontoffice, rooms, reservations, availability, guests, billing, payments, housekeeping, maintenance, dining, kot, inventory, transport, spa, security, cloakroom, events, pricing, loyalty, channels, hr, corporate, shareholder`

### Resource -> Frontend Routes -> Policy Scopes

| Resource | Scope | Frontend Routes | Read Roles | Write Roles |
| :--- | :--- | :--- | :--- | :--- |
| `billing` | `property` | `/folios`, `/billing` | ACCOUNTANT, CEO, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN, VICE_PRESIDENT | ACCOUNTANT, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `channels` | `property` | `/channels` | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN | OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `cloakroom` | `department` | `/cloakroom`, `/security` | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SECURITY_STAFF, SHAREHOLDER, SUPER_ADMIN | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SECURITY_STAFF, SUPER_ADMIN |
| `corporate` | `organization` | `/corporate`, `/executive` | ACCOUNTANT, CEO, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN, VICE_PRESIDENT | CEO, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, SUPER_ADMIN |
| `dining` | `department` | `/dining`, `/kot` | CHEF_KITCHEN, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, RESTAURANT_POS, SHAREHOLDER, SUPER_ADMIN | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, RESTAURANT_POS, SUPER_ADMIN |
| `events` | `department` | `/events` | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `frontoffice` | `property` | `/front-office`, `/check-in` | ACCOUNTANT, CEO, FRONT_DESK, HOUSEKEEPING, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN, VICE_PRESIDENT | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `guest_self` | `self` | `/guest-portal` | ACCOUNTANT, CEO, CHEF_KITCHEN, DRIVER, FRONT_DESK, GUEST, HOUSEKEEPING, HR, MAINTENANCE, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, RESTAURANT_POS, SECURITY_STAFF, SHAREHOLDER, SUPER_ADMIN, TRANSPORT_DISPATCHER, TRANSPORT_VENDOR, VICE_PRESIDENT | FRONT_DESK, GUEST, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `guests` | `property` | `/guests` | ACCOUNTANT, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `housekeeping` | `department` | `/housekeeping`, `/lost-found` | FRONT_DESK, HOUSEKEEPING, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN | FRONT_DESK, HOUSEKEEPING, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `hr` | `department` | `/hr` | HR, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN | HR, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `inventory` | `department` | `/inventory` | ACCOUNTANT, CHEF_KITCHEN, HOUSEKEEPING, MAINTENANCE, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, RESTAURANT_POS, SHAREHOLDER, SUPER_ADMIN | ACCOUNTANT, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `kitchen` | `department` | `/kitchen`, `/kot` | CHEF_KITCHEN, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, RESTAURANT_POS, SHAREHOLDER, SUPER_ADMIN | CHEF_KITCHEN, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, RESTAURANT_POS, SUPER_ADMIN |
| `loyalty` | `organization` | `/loyalty` | CEO, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN, VICE_PRESIDENT | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `maintenance` | `department` | `/maintenance` | FRONT_DESK, MAINTENANCE, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN | FRONT_DESK, MAINTENANCE, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `organizations` | `organization` | `/organization` | CEO, ORG_ADMIN, PRESIDENT, SUPER_ADMIN, VICE_PRESIDENT | ORG_ADMIN, SUPER_ADMIN |
| `payments` | `property` | `/payments` | ACCOUNTANT, CEO, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN, VICE_PRESIDENT | ACCOUNTANT, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `platform` | `platform` | `/platform` | SUPER_ADMIN | SUPER_ADMIN |
| `pricing` | `property` | `/pricing` | ACCOUNTANT, CEO, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN, VICE_PRESIDENT | CEO, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SUPER_ADMIN, VICE_PRESIDENT |
| `properties` | `property` | `/properties` | ACCOUNTANT, CEO, FRONT_DESK, HOUSEKEEPING, HR, MAINTENANCE, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SECURITY_STAFF, SHAREHOLDER, SUPER_ADMIN, TRANSPORT_DISPATCHER, VICE_PRESIDENT | OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `reservations` | `property` | `/reservations`, `/availability` | ACCOUNTANT, CEO, FRONT_DESK, HOUSEKEEPING, MAINTENANCE, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN, VICE_PRESIDENT | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `rooms` | `property` | `/rooms`, `/rates` | ACCOUNTANT, CEO, CHEF_KITCHEN, DRIVER, FRONT_DESK, HOUSEKEEPING, HR, MAINTENANCE, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, PROPERTY_MANAGER, RESTAURANT_POS, SECURITY_STAFF, SHAREHOLDER, SUPER_ADMIN, TRANSPORT_DISPATCHER, VICE_PRESIDENT | FRONT_DESK, HOUSEKEEPING, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `security` | `department` | `/security`, `/cloakroom` | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SECURITY_STAFF, SHAREHOLDER, SUPER_ADMIN | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SECURITY_STAFF, SUPER_ADMIN |
| `shareholder` | `organization` | `/shareholder` | ACCOUNTANT, CEO, OPERATIONS_DIRECTOR, ORG_ADMIN, PRESIDENT, SHAREHOLDER, SUPER_ADMIN, VICE_PRESIDENT | ORG_ADMIN, SUPER_ADMIN |
| `spa` | `department` | `/spa` | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN | FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN |
| `transport` | `department` | `/transport` | DRIVER, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SHAREHOLDER, SUPER_ADMIN, TRANSPORT_DISPATCHER, TRANSPORT_VENDOR | DRIVER, FRONT_DESK, OPERATIONS_DIRECTOR, ORG_ADMIN, PROPERTY_MANAGER, SUPER_ADMIN, TRANSPORT_DISPATCHER |
| `users` | `organization` | `/settings/users` | ORG_ADMIN, SUPER_ADMIN | ORG_ADMIN, SUPER_ADMIN |

## 3. Illustrative Request & Response Examples (Documentation Only)

### 3.1 Dual-Mode Login (`POST /api/v1/auth/login/`)
```json
// Request (example)
{"email": "manager@example-hotel.test", "password": "ExamplePassword123!"}

// Response (example; also sets HttpOnly access_token & refresh_token cookies)
{
  "access": "<jwt-access-token>",
  "refresh": "<jwt-refresh-token>",
  "user": {
    "id": "00000000-0000-0000-0000-000000000001",
    "email": "manager@example-hotel.test",
    "role": "PROPERTY_MANAGER",
    "roles": ["PROPERTY_MANAGER"],
    "permissions": ["rooms:view", "rooms:manage", "reservations:view"],
    "enabled_modules": ["pms", "frontoffice", "rooms", "reservations"],
    "allowed_routes": ["/rooms", "/rates", "/reservations"]
  }
}
```

### 3.2 OTP Registration (`POST /api/v1/auth/send-otp/` -> `verify-otp/` -> `register/`)
```json
// Step 1: POST /api/v1/auth/send-otp/
{"email": "admin@example-hotel.test", "channel": "email", "purpose": "register"}

// Step 2: POST /api/v1/auth/verify-otp/ -> returns single-use verification_token
{"email": "admin@example-hotel.test", "otp": "123456", "purpose": "register"}

// Step 3: POST /api/v1/auth/register/
{
  "verification_token": "<single-use-verification-token>",
  "email": "admin@example-hotel.test",
  "password": "StrongPassword!123",
  "organization_name": "Example Hospitality Group",
  "first_name": "Ada",
  "last_name": "Lovelace"
}
```

### 3.3 Organization & Property Switching
- `POST /api/v1/auth/switch-tenant/` -> `{"tenant_id": "<org-uuid>"}`
- `POST /api/v1/auth/switch-property/` -> `{"property_id": "<property-uuid>"}`
- `POST /api/v1/auth/refresh/` -> rotates refresh token (blacklisting old token)

### 3.4 Validation Error Example (`400 Bad Request`)
```json
{
  "success": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "rateMultiplier: rateMultiplier must be greater than zero.",
    "details": {"rateMultiplier": ["rateMultiplier must be greater than zero."]}
  },
  "meta": {"request_id": "00000000-0000-0000-0000-000000000002", "timestamp": "2026-12-09T00:00:00+00:00"}
}
```

### 3.5 WebSocket Event Contract (`/ws/` & `/ws/<channel>/`)
- **Authentication Order**: `Authorization: Bearer <jwt>` -> `access_token` HttpOnly cookie -> `Sec-WebSocket-Protocol: bearer.<jwt>` -> `?token=<jwt>` (disabled in production via `WS_ALLOW_QUERY_TOKEN=False`).
- **Subscribe**: `{"action": "subscribe", "channel": "kot_<property_uuid>"}`
- **Event Envelope (example)**:
```json
{
  "channel": "kot",
  "payload": {
    "eventId": "00000000-0000-0000-0000-000000000010",
    "eventVersion": 1,
    "sequenceNumber": 12,
    "organizationId": "00000000-0000-0000-0000-000000000001",
    "propertyId": "00000000-0000-0000-0000-000000000003",
    "channel": "kot",
    "event": "KOT_ORDER_FIRED",
    "entityType": "KOTTicket",
    "entityId": "00000000-0000-0000-0000-000000000020",
    "occurredAt": "2026-12-09T00:00:00+00:00",
    "deliveryStatus": "BROADCAST",
    "data": {"ticketNumber": "KOT-1001", "status": "pending"}
  }
}
```
- **Acknowledge & Recovery**: `{"action": "ack", "eventId": "<uuid>"}` or `POST /api/v1/events/ack/`; missed events via `{"action": "replay", "channel": "kot", "since": 0}` or `GET /api/v1/events/replay/?channel=kot&since=0`.

## 4. Complete OpenAPI `/api/v1/` Endpoint Inventory

Total OpenAPI Paths: **264** (`0` schema validation errors)

### Authentication & User Context (39 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `POST` | `/api/v1/auth/change-password/` | `auth_change_password_create` |
| `GET` | `/api/v1/auth/csrf/` | `auth_csrf_retrieve` |
| `GET` | `/api/v1/auth/health/` | `auth_health_retrieve` |
| `POST` | `/api/v1/auth/login/` | `auth_login_create` |
| `POST` | `/api/v1/auth/logout/` | `auth_logout_create` |
| `GET` | `/api/v1/auth/me/` | `auth_me_retrieve` |
| `POST` | `/api/v1/auth/password-reset/` | `auth_password_reset_create` |
| `POST` | `/api/v1/auth/password-reset/confirm/` | `auth_password_reset_confirm_create` |
| `POST` | `/api/v1/auth/password-reset/request/` | `auth_password_reset_request_create` |
| `GET` | `/api/v1/auth/permissions/` | `auth_permissions_retrieve` |
| `GET` | `/api/v1/auth/ready/` | `auth_ready_retrieve` |
| `POST` | `/api/v1/auth/refresh/` | `auth_refresh_create` |
| `POST` | `/api/v1/auth/register-institution/` | `auth_register_institution_create` |
| `POST` | `/api/v1/auth/register/` | `auth_register_create` |
| `POST` | `/api/v1/auth/register/send-otp/` | `auth_register_send_otp_create` |
| `POST` | `/api/v1/auth/register/verify-otp/` | `auth_register_verify_otp_create` |
| `GET` | `/api/v1/auth/role-assignments/` | `auth_role_assignments_list` |
| `POST` | `/api/v1/auth/role-assignments/` | `auth_role_assignments_create` |
| `GET` | `/api/v1/auth/role-assignments/{id}/` | `auth_role_assignments_retrieve` |
| `PUT` | `/api/v1/auth/role-assignments/{id}/` | `auth_role_assignments_update` |
| `PATCH` | `/api/v1/auth/role-assignments/{id}/` | `auth_role_assignments_partial_update` |
| `DELETE` | `/api/v1/auth/role-assignments/{id}/` | `auth_role_assignments_destroy` |
| `POST` | `/api/v1/auth/send-otp/` | `auth_send_otp_create` |
| `POST` | `/api/v1/auth/switch-property/` | `auth_switch_property_create` |
| `POST` | `/api/v1/auth/switch-tenant/` | `auth_switch_tenant_create` |
| `GET` | `/api/v1/auth/tenants/` | `auth_tenants_retrieve` |
| `GET` | `/api/v1/auth/tenants/{id}/` | `auth_tenants_retrieve_by_id` |
| `GET` | `/api/v1/auth/users/` | `auth_users_list` |
| `POST` | `/api/v1/auth/users/` | `auth_users_create` |
| `GET` | `/api/v1/auth/users/{id}/` | `auth_users_retrieve` |
| `PUT` | `/api/v1/auth/users/{id}/` | `auth_users_update` |
| `PATCH` | `/api/v1/auth/users/{id}/` | `auth_users_partial_update` |
| `DELETE` | `/api/v1/auth/users/{id}/` | `auth_users_destroy` |
| `POST` | `/api/v1/auth/users/{id}/activate/` | `auth_users_activate_create` |
| `POST` | `/api/v1/auth/users/{id}/deactivate/` | `auth_users_deactivate_create` |
| `POST` | `/api/v1/auth/users/{id}/reset-password/` | `auth_users_reset_password_create` |
| `POST` | `/api/v1/auth/users/{id}/toggle-active/` | `auth_users_toggle_active_create` |
| `POST` | `/api/v1/auth/users/{id}/toggle-status/` | `auth_users_toggle_status_create` |
| `POST` | `/api/v1/auth/verify-otp/` | `auth_verify_otp_create` |

### Availability & Inventory (1 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/availability/search/` | `availability_search_retrieve` |

### Banquets, Events & Real-Time Replay (15 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/events/` | `events_retrieve` |
| `POST` | `/api/v1/events/` | `events_create` |
| `PATCH` | `/api/v1/events/` | `events_partial_update` |
| `POST` | `/api/v1/events/ack/` | `events_ack_create` |
| `GET` | `/api/v1/events/replay/` | `events_replay_retrieve` |
| `GET` | `/api/v1/events/venues/` | `events_venues_retrieve` |
| `POST` | `/api/v1/events/venues/` | `events_venues_create` |
| `GET` | `/api/v1/events/venues/{id}/` | `events_venues_retrieve_by_id` |
| `POST` | `/api/v1/events/venues/{id}/` | `events_venues_create_by_id` |
| `GET` | `/api/v1/events/venues/{id}/availability/` | `events_venues_availability_retrieve_by_id` |
| `GET` | `/api/v1/events/{id}/` | `events_retrieve_by_id` |
| `POST` | `/api/v1/events/{id}/` | `events_create_by_id` |
| `PATCH` | `/api/v1/events/{id}/` | `events_partial_update_by_id` |
| `GET` | `/api/v1/events/{id}/folio/` | `events_folio_retrieve_by_id` |
| `POST` | `/api/v1/events/{id}/folio/` | `events_folio_create_by_id` |

### Cloakroom & Luggage (5 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/cloakroom/tickets/` | `cloakroom_tickets_retrieve` |
| `POST` | `/api/v1/cloakroom/tickets/` | `cloakroom_tickets_create` |
| `GET` | `/api/v1/cloakroom/tickets/{id}/` | `cloakroom_tickets_retrieve_by_id` |
| `POST` | `/api/v1/cloakroom/tickets/{id}/` | `cloakroom_tickets_create_by_id` |
| `POST` | `/api/v1/cloakroom/tickets/{id}/release/` | `cloakroom_tickets_release_create_by_id` |

### Corporate Governance (23 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/corporate/executive-assignments/` | `corporate_executive_assignments_list` |
| `POST` | `/api/v1/corporate/executive-assignments/` | `corporate_executive_assignments_create` |
| `GET` | `/api/v1/corporate/executive-assignments/{id}/` | `corporate_executive_assignments_retrieve` |
| `PUT` | `/api/v1/corporate/executive-assignments/{id}/` | `corporate_executive_assignments_update` |
| `PATCH` | `/api/v1/corporate/executive-assignments/{id}/` | `corporate_executive_assignments_partial_update` |
| `DELETE` | `/api/v1/corporate/executive-assignments/{id}/` | `corporate_executive_assignments_destroy` |
| `GET` | `/api/v1/corporate/export-board-pack/` | `corporate_export_board_pack_retrieve` |
| `GET` | `/api/v1/corporate/kpis/` | `corporate_kpis_retrieve` |
| `GET` | `/api/v1/corporate/occupancy-trend/` | `corporate_occupancy_trend_retrieve` |
| `GET` | `/api/v1/corporate/property-comparison/` | `corporate_property_comparison_retrieve` |
| `GET` | `/api/v1/corporate/property-groups/` | `corporate_property_groups_list` |
| `POST` | `/api/v1/corporate/property-groups/` | `corporate_property_groups_create` |
| `GET` | `/api/v1/corporate/property-groups/{id}/` | `corporate_property_groups_retrieve` |
| `PUT` | `/api/v1/corporate/property-groups/{id}/` | `corporate_property_groups_update` |
| `PATCH` | `/api/v1/corporate/property-groups/{id}/` | `corporate_property_groups_partial_update` |
| `DELETE` | `/api/v1/corporate/property-groups/{id}/` | `corporate_property_groups_destroy` |
| `GET` | `/api/v1/corporate/regions/` | `corporate_regions_list` |
| `POST` | `/api/v1/corporate/regions/` | `corporate_regions_create` |
| `GET` | `/api/v1/corporate/regions/{id}/` | `corporate_regions_retrieve` |
| `PUT` | `/api/v1/corporate/regions/{id}/` | `corporate_regions_update` |
| `PATCH` | `/api/v1/corporate/regions/{id}/` | `corporate_regions_partial_update` |
| `DELETE` | `/api/v1/corporate/regions/{id}/` | `corporate_regions_destroy` |
| `GET` | `/api/v1/corporate/revenue-mix/` | `corporate_revenue_mix_retrieve` |

### Dining POS (53 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/dining/kot/` | `dining_kot_retrieve` |
| `POST` | `/api/v1/dining/kot/` | `dining_kot_create` |
| `PATCH` | `/api/v1/dining/kot/` | `dining_kot_partial_update` |
| `GET` | `/api/v1/dining/kot/{id}/` | `dining_kot_retrieve_by_id` |
| `POST` | `/api/v1/dining/kot/{id}/` | `dining_kot_create_by_id` |
| `PATCH` | `/api/v1/dining/kot/{id}/` | `dining_kot_partial_update_by_id` |
| `POST` | `/api/v1/dining/kot/{id}/cancel/` | `dining_kot_cancel_create_by_id` |
| `PATCH` | `/api/v1/dining/kot/{id}/items/{item_id}/status/` | `dining_kot_items_status_partial_update_by_id` |
| `GET` | `/api/v1/dining/kot/{id}/status/` | `dining_kot_status_retrieve_by_id` |
| `POST` | `/api/v1/dining/kot/{id}/status/` | `dining_kot_status_create_by_id` |
| `PATCH` | `/api/v1/dining/kot/{id}/status/` | `dining_kot_status_partial_update_by_id` |
| `GET` | `/api/v1/dining/menu-items/` | `dining_menu_items_retrieve` |
| `POST` | `/api/v1/dining/menu-items/` | `dining_menu_items_create` |
| `PUT` | `/api/v1/dining/menu-items/` | `dining_menu_items_update` |
| `PATCH` | `/api/v1/dining/menu-items/` | `dining_menu_items_partial_update` |
| `DELETE` | `/api/v1/dining/menu-items/` | `dining_menu_items_destroy` |
| `GET` | `/api/v1/dining/menu-items/{id}/` | `dining_menu_items_retrieve_by_id` |
| `POST` | `/api/v1/dining/menu-items/{id}/` | `dining_menu_items_create_by_id` |
| `PUT` | `/api/v1/dining/menu-items/{id}/` | `dining_menu_items_update_by_id` |
| `PATCH` | `/api/v1/dining/menu-items/{id}/` | `dining_menu_items_partial_update_by_id` |
| `DELETE` | `/api/v1/dining/menu-items/{id}/` | `dining_menu_items_destroy_by_id` |
| `GET` | `/api/v1/dining/menu/` | `dining_menu_retrieve` |
| `POST` | `/api/v1/dining/menu/` | `dining_menu_create` |
| `PUT` | `/api/v1/dining/menu/` | `dining_menu_update` |
| `PATCH` | `/api/v1/dining/menu/` | `dining_menu_partial_update` |
| `DELETE` | `/api/v1/dining/menu/` | `dining_menu_destroy` |
| `GET` | `/api/v1/dining/menu/{id}/` | `dining_menu_retrieve_by_id` |
| `POST` | `/api/v1/dining/menu/{id}/` | `dining_menu_create_by_id` |
| `PUT` | `/api/v1/dining/menu/{id}/` | `dining_menu_update_by_id` |
| `PATCH` | `/api/v1/dining/menu/{id}/` | `dining_menu_partial_update_by_id` |
| `DELETE` | `/api/v1/dining/menu/{id}/` | `dining_menu_destroy_by_id` |
| `GET` | `/api/v1/dining/orders/` | `dining_orders_retrieve` |
| `POST` | `/api/v1/dining/orders/` | `dining_orders_create` |
| `PATCH` | `/api/v1/dining/orders/` | `dining_orders_partial_update` |
| `POST` | `/api/v1/dining/orders/folio/` | `dining_orders_folio_create` |
| `POST` | `/api/v1/dining/orders/kot/` | `dining_orders_kot_create` |
| `GET` | `/api/v1/dining/orders/{id}/` | `dining_orders_retrieve_by_id` |
| `POST` | `/api/v1/dining/orders/{id}/` | `dining_orders_create_by_id` |
| `PATCH` | `/api/v1/dining/orders/{id}/` | `dining_orders_partial_update_by_id` |
| `POST` | `/api/v1/dining/orders/{id}/bill/` | `dining_orders_bill_create_by_id` |
| `POST` | `/api/v1/dining/orders/{id}/status/` | `dining_orders_status_create_by_id` |
| `PATCH` | `/api/v1/dining/orders/{id}/status/` | `dining_orders_status_partial_update_by_id` |
| `POST` | `/api/v1/dining/orders/{order_id}/post-to-room/` | `dining_orders_post_to_room_create` |
| `GET` | `/api/v1/dining/tables/` | `dining_tables_retrieve` |
| `POST` | `/api/v1/dining/tables/` | `dining_tables_create` |
| `PUT` | `/api/v1/dining/tables/` | `dining_tables_update` |
| `PATCH` | `/api/v1/dining/tables/` | `dining_tables_partial_update` |
| `DELETE` | `/api/v1/dining/tables/` | `dining_tables_destroy` |
| `GET` | `/api/v1/dining/tables/{id}/` | `dining_tables_retrieve_by_id` |
| `POST` | `/api/v1/dining/tables/{id}/` | `dining_tables_create_by_id` |
| `PUT` | `/api/v1/dining/tables/{id}/` | `dining_tables_update_by_id` |
| `PATCH` | `/api/v1/dining/tables/{id}/` | `dining_tables_partial_update_by_id` |
| `DELETE` | `/api/v1/dining/tables/{id}/` | `dining_tables_destroy_by_id` |

### Dynamic Pricing (21 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/pricing/` | `pricing_list` |
| `POST` | `/api/v1/pricing/` | `pricing_create` |
| `GET` | `/api/v1/pricing/demand-bands/` | `pricing_demand_bands_retrieve` |
| `GET` | `/api/v1/pricing/effective-rates/` | `pricing_effective_rates_retrieve` |
| `POST` | `/api/v1/pricing/overrides/` | `pricing_overrides_create` |
| `GET` | `/api/v1/pricing/rules/` | `pricing_rules_list` |
| `POST` | `/api/v1/pricing/rules/` | `pricing_rules_create` |
| `GET` | `/api/v1/pricing/rules/demand-bands/` | `pricing_rules_demand_bands_retrieve` |
| `GET` | `/api/v1/pricing/rules/effective-rates/` | `pricing_rules_effective_rates_retrieve` |
| `POST` | `/api/v1/pricing/rules/overrides/` | `pricing_rules_overrides_create` |
| `GET` | `/api/v1/pricing/rules/rules/` | `pricing_rules_rules_retrieve` |
| `GET` | `/api/v1/pricing/rules/{id}/` | `pricing_rules_retrieve` |
| `PUT` | `/api/v1/pricing/rules/{id}/` | `pricing_rules_update` |
| `PATCH` | `/api/v1/pricing/rules/{id}/` | `pricing_rules_partial_update` |
| `DELETE` | `/api/v1/pricing/rules/{id}/` | `pricing_rules_destroy` |
| `DELETE` | `/api/v1/pricing/rules/{id}/overrides/` | `pricing_rules_overrides_destroy` |
| `GET` | `/api/v1/pricing/{id}/` | `pricing_retrieve` |
| `PUT` | `/api/v1/pricing/{id}/` | `pricing_update` |
| `PATCH` | `/api/v1/pricing/{id}/` | `pricing_partial_update` |
| `DELETE` | `/api/v1/pricing/{id}/` | `pricing_destroy` |
| `DELETE` | `/api/v1/pricing/{id}/overrides/` | `pricing_overrides_destroy` |

### Executive Analytics (5 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/executive/export-board-pack/` | `executive_export_board_pack_retrieve` |
| `GET` | `/api/v1/executive/kpis/` | `executive_kpis_retrieve` |
| `GET` | `/api/v1/executive/occupancy-trend/` | `executive_occupancy_trend_retrieve` |
| `GET` | `/api/v1/executive/property-comparison/` | `executive_property_comparison_retrieve` |
| `GET` | `/api/v1/executive/revenue-mix/` | `executive_revenue_mix_retrieve` |

### Finance & GL Export (1 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/finance/gl-export/` | `finance_gl_export_retrieve` |

### Front Office & Stays (5 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `POST` | `/api/v1/frontoffice/check-in/` | `frontoffice_check_in_create` |
| `POST` | `/api/v1/frontoffice/check-out/` | `frontoffice_check_out_create` |
| `GET` | `/api/v1/frontoffice/stays/` | `frontoffice_stays_list` |
| `GET` | `/api/v1/frontoffice/stays/{id}/` | `frontoffice_stays_retrieve` |
| `POST` | `/api/v1/frontoffice/transfer-room/` | `frontoffice_transfer_room_create` |

### Guest CRM (6 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/guests/` | `guests_list` |
| `POST` | `/api/v1/guests/` | `guests_create` |
| `GET` | `/api/v1/guests/{id}/` | `guests_retrieve` |
| `PUT` | `/api/v1/guests/{id}/` | `guests_update` |
| `PATCH` | `/api/v1/guests/{id}/` | `guests_partial_update` |
| `DELETE` | `/api/v1/guests/{id}/` | `guests_destroy` |

### Health & Readiness Probes (2 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health/` | `health_retrieve` |
| `GET` | `/api/v1/ready/` | `ready_retrieve` |

### Housekeeping & Lost-Found (11 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/housekeeping/lost-found/` | `housekeeping_lost_found_retrieve` |
| `POST` | `/api/v1/housekeeping/lost-found/` | `housekeeping_lost_found_create` |
| `POST` | `/api/v1/housekeeping/lost-found/{id}/claim/` | `housekeeping_lost_found_claim_create_by_id` |
| `GET` | `/api/v1/housekeeping/tasks/` | `housekeeping_tasks_retrieve` |
| `POST` | `/api/v1/housekeeping/tasks/` | `housekeeping_tasks_create` |
| `PATCH` | `/api/v1/housekeeping/tasks/` | `housekeeping_tasks_partial_update` |
| `GET` | `/api/v1/housekeeping/tasks/{id}/` | `housekeeping_tasks_retrieve_by_id` |
| `POST` | `/api/v1/housekeeping/tasks/{id}/` | `housekeeping_tasks_create_by_id` |
| `PATCH` | `/api/v1/housekeeping/tasks/{id}/` | `housekeeping_tasks_partial_update_by_id` |
| `POST` | `/api/v1/housekeeping/tasks/{id}/assign/` | `housekeeping_tasks_assign_create_by_id` |
| `POST` | `/api/v1/housekeeping/tasks/{id}/checklist/` | `housekeeping_tasks_checklist_create_by_id` |

### Human Resources & Attendance (7 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/hr/reports/` | `hr_reports_retrieve` |
| `GET` | `/api/v1/hr/staff/` | `hr_staff_retrieve` |
| `POST` | `/api/v1/hr/staff/` | `hr_staff_create` |
| `PATCH` | `/api/v1/hr/staff/` | `hr_staff_partial_update` |
| `GET` | `/api/v1/hr/staff/{id}/` | `hr_staff_retrieve_by_id` |
| `POST` | `/api/v1/hr/staff/{id}/` | `hr_staff_create_by_id` |
| `PATCH` | `/api/v1/hr/staff/{id}/` | `hr_staff_partial_update_by_id` |

### Inventory & Procurement (15 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/inventory/movements/` | `inventory_movements_retrieve` |
| `GET` | `/api/v1/inventory/po/` | `inventory_po_retrieve` |
| `POST` | `/api/v1/inventory/po/` | `inventory_po_create` |
| `PATCH` | `/api/v1/inventory/po/` | `inventory_po_partial_update` |
| `GET` | `/api/v1/inventory/po/{id}/` | `inventory_po_retrieve_by_id` |
| `POST` | `/api/v1/inventory/po/{id}/` | `inventory_po_create_by_id` |
| `PATCH` | `/api/v1/inventory/po/{id}/` | `inventory_po_partial_update_by_id` |
| `POST` | `/api/v1/inventory/po/{id}/receive/` | `inventory_po_receive_create_by_id` |
| `GET` | `/api/v1/inventory/stock/` | `inventory_stock_retrieve` |
| `POST` | `/api/v1/inventory/stock/` | `inventory_stock_create` |
| `PATCH` | `/api/v1/inventory/stock/` | `inventory_stock_partial_update` |
| `GET` | `/api/v1/inventory/stock/{id}/` | `inventory_stock_retrieve_by_id` |
| `POST` | `/api/v1/inventory/stock/{id}/` | `inventory_stock_create_by_id` |
| `PATCH` | `/api/v1/inventory/stock/{id}/` | `inventory_stock_partial_update_by_id` |
| `POST` | `/api/v1/inventory/stock/{id}/consume/` | `inventory_stock_consume_create_by_id` |

### Kitchen Display (KOT/KDS) (14 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/kot/events/` | `kot_events_retrieve` |
| `GET` | `/api/v1/kot/kds/` | `kot_kds_retrieve` |
| `GET` | `/api/v1/kot/orders/` | `kot_orders_retrieve` |
| `POST` | `/api/v1/kot/orders/` | `kot_orders_create` |
| `PATCH` | `/api/v1/kot/orders/` | `kot_orders_partial_update` |
| `GET` | `/api/v1/kot/orders/{id}/` | `kot_orders_retrieve_by_id` |
| `POST` | `/api/v1/kot/orders/{id}/` | `kot_orders_create_by_id` |
| `PATCH` | `/api/v1/kot/orders/{id}/` | `kot_orders_partial_update_by_id` |
| `POST` | `/api/v1/kot/orders/{id}/cancel/` | `kot_orders_cancel_create_by_id` |
| `PATCH` | `/api/v1/kot/orders/{id}/items/{item_id}/status/` | `kot_orders_items_status_partial_update_by_id` |
| `GET` | `/api/v1/kot/orders/{id}/status/` | `kot_orders_status_retrieve_by_id` |
| `POST` | `/api/v1/kot/orders/{id}/status/` | `kot_orders_status_create_by_id` |
| `PATCH` | `/api/v1/kot/orders/{id}/status/` | `kot_orders_status_partial_update_by_id` |
| `GET` | `/api/v1/kot/stations/` | `kot_stations_retrieve` |

### Loyalty & Guest Reviews (8 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/loyalty/campaigns/` | `loyalty_campaigns_retrieve` |
| `POST` | `/api/v1/loyalty/campaigns/` | `loyalty_campaigns_create` |
| `GET` | `/api/v1/loyalty/members/` | `loyalty_members_retrieve` |
| `POST` | `/api/v1/loyalty/members/` | `loyalty_members_create` |
| `GET` | `/api/v1/loyalty/reviews/` | `loyalty_reviews_retrieve` |
| `POST` | `/api/v1/loyalty/reviews/` | `loyalty_reviews_create` |
| `GET` | `/api/v1/loyalty/tiers/` | `loyalty_tiers_retrieve` |
| `POST` | `/api/v1/loyalty/{id}/respond/` | `loyalty_respond_create_by_id` |

### Maintenance & Engineering (14 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/maintenance/tickets/` | `maintenance_tickets_retrieve` |
| `POST` | `/api/v1/maintenance/tickets/` | `maintenance_tickets_create` |
| `PATCH` | `/api/v1/maintenance/tickets/` | `maintenance_tickets_partial_update` |
| `GET` | `/api/v1/maintenance/tickets/{id}/` | `maintenance_tickets_retrieve_by_id` |
| `POST` | `/api/v1/maintenance/tickets/{id}/` | `maintenance_tickets_create_by_id` |
| `PATCH` | `/api/v1/maintenance/tickets/{id}/` | `maintenance_tickets_partial_update_by_id` |
| `POST` | `/api/v1/maintenance/tickets/{id}/assign/` | `maintenance_tickets_assign_create_by_id` |
| `GET` | `/api/v1/maintenance/work-orders/` | `maintenance_work_orders_retrieve` |
| `POST` | `/api/v1/maintenance/work-orders/` | `maintenance_work_orders_create` |
| `PATCH` | `/api/v1/maintenance/work-orders/` | `maintenance_work_orders_partial_update` |
| `GET` | `/api/v1/maintenance/work-orders/{id}/` | `maintenance_work_orders_retrieve_by_id` |
| `POST` | `/api/v1/maintenance/work-orders/{id}/` | `maintenance_work_orders_create_by_id` |
| `PATCH` | `/api/v1/maintenance/work-orders/{id}/` | `maintenance_work_orders_partial_update_by_id` |
| `POST` | `/api/v1/maintenance/work-orders/{id}/assign/` | `maintenance_work_orders_assign_create_by_id` |

### Multi-Tenancy Gateway (2 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/tenants/` | `tenants_retrieve` |
| `GET` | `/api/v1/tenants/{id}/` | `tenants_retrieve_by_id` |

### OTA Channels Config (9 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/channels/` | `channels_retrieve` |
| `POST` | `/api/v1/channels/` | `channels_create` |
| `PATCH` | `/api/v1/channels/` | `channels_partial_update` |
| `POST` | `/api/v1/channels/sync/` | `channels_sync_create` |
| `GET` | `/api/v1/channels/{id}/` | `channels_retrieve_by_id` |
| `POST` | `/api/v1/channels/{id}/` | `channels_create_by_id` |
| `PATCH` | `/api/v1/channels/{id}/` | `channels_partial_update_by_id` |
| `GET` | `/api/v1/channels/{id}/mappings/` | `channels_mappings_retrieve_by_id` |
| `POST` | `/api/v1/channels/{id}/mappings/` | `channels_mappings_create_by_id` |

### Organizations & Subscriptions (10 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/organizations/` | `organizations_list` |
| `POST` | `/api/v1/organizations/` | `organizations_create` |
| `GET` | `/api/v1/organizations/subscription/` | `organizations_subscription_retrieve` |
| `POST` | `/api/v1/organizations/switch-plan/` | `organizations_switch_plan_create` |
| `GET` | `/api/v1/organizations/{id}/` | `organizations_retrieve` |
| `PUT` | `/api/v1/organizations/{id}/` | `organizations_update` |
| `PATCH` | `/api/v1/organizations/{id}/` | `organizations_partial_update` |
| `DELETE` | `/api/v1/organizations/{id}/` | `organizations_destroy` |
| `POST` | `/api/v1/organizations/{id}/set-tier/` | `organizations_set_tier_create` |
| `POST` | `/api/v1/organizations/{id}/toggle-status/` | `organizations_toggle_status_create` |

### Payments & Refunds (8 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/payments/` | `payments_list` |
| `POST` | `/api/v1/payments/` | `payments_create` |
| `POST` | `/api/v1/payments/split/` | `payments_split_create` |
| `GET` | `/api/v1/payments/{id}/` | `payments_retrieve` |
| `PUT` | `/api/v1/payments/{id}/` | `payments_update` |
| `PATCH` | `/api/v1/payments/{id}/` | `payments_partial_update` |
| `DELETE` | `/api/v1/payments/{id}/` | `payments_destroy` |
| `POST` | `/api/v1/payments/{id}/refund/` | `payments_refund_create` |

### Properties & Infrastructure (23 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/buildings/` | `buildings_list` |
| `POST` | `/api/v1/buildings/` | `buildings_create` |
| `GET` | `/api/v1/buildings/{id}/` | `buildings_retrieve` |
| `PUT` | `/api/v1/buildings/{id}/` | `buildings_update` |
| `PATCH` | `/api/v1/buildings/{id}/` | `buildings_partial_update` |
| `DELETE` | `/api/v1/buildings/{id}/` | `buildings_destroy` |
| `GET` | `/api/v1/buildings/{id}/floors/` | `buildings_floors_retrieve` |
| `GET` | `/api/v1/floors/` | `floors_list` |
| `POST` | `/api/v1/floors/` | `floors_create` |
| `GET` | `/api/v1/floors/{id}/` | `floors_retrieve` |
| `PUT` | `/api/v1/floors/{id}/` | `floors_update` |
| `PATCH` | `/api/v1/floors/{id}/` | `floors_partial_update` |
| `DELETE` | `/api/v1/floors/{id}/` | `floors_destroy` |
| `GET` | `/api/v1/properties/` | `properties_list` |
| `POST` | `/api/v1/properties/` | `properties_create` |
| `GET` | `/api/v1/properties/{id}/` | `properties_retrieve` |
| `PUT` | `/api/v1/properties/{id}/` | `properties_update` |
| `PATCH` | `/api/v1/properties/{id}/` | `properties_partial_update` |
| `DELETE` | `/api/v1/properties/{id}/` | `properties_destroy` |
| `GET` | `/api/v1/properties/{id}/buildings/` | `properties_buildings_retrieve` |
| `GET` | `/api/v1/properties/{id}/policies/` | `properties_policies_retrieve` |
| `PUT` | `/api/v1/properties/{id}/policies/` | `properties_policies_update` |
| `PATCH` | `/api/v1/properties/{id}/policies/` | `properties_policies_partial_update` |

### Reservations Engine (19 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/reservations/` | `reservations_list` |
| `POST` | `/api/v1/reservations/` | `reservations_create` |
| `POST` | `/api/v1/reservations/digital-check-in/` | `reservations_digital_check_in_create` |
| `GET` | `/api/v1/reservations/in-house/` | `reservations_in_house_retrieve` |
| `GET` | `/api/v1/reservations/my/` | `reservations_my_retrieve` |
| `GET` | `/api/v1/reservations/today-arrivals/` | `reservations_today_arrivals_retrieve` |
| `GET` | `/api/v1/reservations/today-departures/` | `reservations_today_departures_retrieve` |
| `POST` | `/api/v1/reservations/wizard-submit/` | `reservations_wizard_submit_create` |
| `GET` | `/api/v1/reservations/{id}/` | `reservations_retrieve` |
| `PUT` | `/api/v1/reservations/{id}/` | `reservations_update` |
| `PATCH` | `/api/v1/reservations/{id}/` | `reservations_partial_update` |
| `DELETE` | `/api/v1/reservations/{id}/` | `reservations_destroy` |
| `POST` | `/api/v1/reservations/{id}/cancel/` | `reservations_cancel_create` |
| `POST` | `/api/v1/reservations/{id}/check-in/` | `reservations_check_in_create` |
| `POST` | `/api/v1/reservations/{id}/check-out/` | `reservations_check_out_create` |
| `POST` | `/api/v1/reservations/{id}/digital-check-in/` | `reservations_digital_check_in_create_by_id` |
| `POST` | `/api/v1/reservations/{id}/digital-checkin/` | `reservations_digital_checkin_create` |
| `POST` | `/api/v1/reservations/{id}/modify/` | `reservations_modify_create` |
| `PATCH` | `/api/v1/reservations/{id}/modify/` | `reservations_modify_partial_update` |

### Rooms & Rate Plans (40 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/rooms/` | `rooms_list` |
| `POST` | `/api/v1/rooms/` | `rooms_create` |
| `GET` | `/api/v1/rooms/amenities/` | `rooms_amenities_list` |
| `POST` | `/api/v1/rooms/amenities/` | `rooms_amenities_create` |
| `GET` | `/api/v1/rooms/amenities/{id}/` | `rooms_amenities_retrieve` |
| `PUT` | `/api/v1/rooms/amenities/{id}/` | `rooms_amenities_update` |
| `PATCH` | `/api/v1/rooms/amenities/{id}/` | `rooms_amenities_partial_update` |
| `DELETE` | `/api/v1/rooms/amenities/{id}/` | `rooms_amenities_destroy` |
| `GET` | `/api/v1/rooms/rate-plans/` | `rooms_rate_plans_list` |
| `POST` | `/api/v1/rooms/rate-plans/` | `rooms_rate_plans_create` |
| `GET` | `/api/v1/rooms/rate-plans/{id}/` | `rooms_rate_plans_retrieve` |
| `PUT` | `/api/v1/rooms/rate-plans/{id}/` | `rooms_rate_plans_update` |
| `PATCH` | `/api/v1/rooms/rate-plans/{id}/` | `rooms_rate_plans_partial_update` |
| `DELETE` | `/api/v1/rooms/rate-plans/{id}/` | `rooms_rate_plans_destroy` |
| `GET` | `/api/v1/rooms/rates/` | `rooms_rates_list` |
| `POST` | `/api/v1/rooms/rates/` | `rooms_rates_create` |
| `GET` | `/api/v1/rooms/rates/{id}/` | `rooms_rates_retrieve` |
| `PUT` | `/api/v1/rooms/rates/{id}/` | `rooms_rates_update` |
| `PATCH` | `/api/v1/rooms/rates/{id}/` | `rooms_rates_partial_update` |
| `DELETE` | `/api/v1/rooms/rates/{id}/` | `rooms_rates_destroy` |
| `GET` | `/api/v1/rooms/rooms/` | `rooms_rooms_list` |
| `POST` | `/api/v1/rooms/rooms/` | `rooms_rooms_create` |
| `GET` | `/api/v1/rooms/rooms/{id}/` | `rooms_rooms_retrieve` |
| `PUT` | `/api/v1/rooms/rooms/{id}/` | `rooms_rooms_update` |
| `PATCH` | `/api/v1/rooms/rooms/{id}/` | `rooms_rooms_partial_update` |
| `DELETE` | `/api/v1/rooms/rooms/{id}/` | `rooms_rooms_destroy` |
| `POST` | `/api/v1/rooms/rooms/{id}/status-transition/` | `rooms_rooms_status_transition_create` |
| `POST` | `/api/v1/rooms/rooms/{id}/transfer/` | `rooms_rooms_transfer_create` |
| `GET` | `/api/v1/rooms/types/` | `rooms_types_list` |
| `POST` | `/api/v1/rooms/types/` | `rooms_types_create` |
| `GET` | `/api/v1/rooms/types/{id}/` | `rooms_types_retrieve` |
| `PUT` | `/api/v1/rooms/types/{id}/` | `rooms_types_update` |
| `PATCH` | `/api/v1/rooms/types/{id}/` | `rooms_types_partial_update` |
| `DELETE` | `/api/v1/rooms/types/{id}/` | `rooms_types_destroy` |
| `GET` | `/api/v1/rooms/{id}/` | `rooms_retrieve` |
| `PUT` | `/api/v1/rooms/{id}/` | `rooms_update` |
| `PATCH` | `/api/v1/rooms/{id}/` | `rooms_partial_update` |
| `DELETE` | `/api/v1/rooms/{id}/` | `rooms_destroy` |
| `POST` | `/api/v1/rooms/{id}/status-transition/` | `rooms_status_transition_create` |
| `POST` | `/api/v1/rooms/{id}/transfer/` | `rooms_transfer_create` |

### SaaS Platform Admin (37 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/platform/audit-logs/` | `platform_audit_logs_retrieve` |
| `GET` | `/api/v1/platform/billing-records/` | `platform_billing_records_list` |
| `POST` | `/api/v1/platform/billing-records/` | `platform_billing_records_create` |
| `GET` | `/api/v1/platform/billing-records/{id}/` | `platform_billing_records_retrieve` |
| `PUT` | `/api/v1/platform/billing-records/{id}/` | `platform_billing_records_update` |
| `PATCH` | `/api/v1/platform/billing-records/{id}/` | `platform_billing_records_partial_update` |
| `DELETE` | `/api/v1/platform/billing-records/{id}/` | `platform_billing_records_destroy` |
| `POST` | `/api/v1/platform/billing-records/{id}/mark-paid/` | `platform_billing_records_mark_paid_create` |
| `GET` | `/api/v1/platform/health/` | `platform_health_retrieve` |
| `GET` | `/api/v1/platform/plans/` | `platform_plans_list` |
| `POST` | `/api/v1/platform/plans/` | `platform_plans_create` |
| `GET` | `/api/v1/platform/plans/{code}/` | `platform_plans_retrieve` |
| `PUT` | `/api/v1/platform/plans/{code}/` | `platform_plans_update` |
| `PATCH` | `/api/v1/platform/plans/{code}/` | `platform_plans_partial_update` |
| `DELETE` | `/api/v1/platform/plans/{code}/` | `platform_plans_destroy` |
| `GET` | `/api/v1/platform/stats/` | `platform_stats_retrieve` |
| `GET` | `/api/v1/platform/system/health/` | `platform_system_health_retrieve` |
| `GET` | `/api/v1/platform/tenants/` | `platform_tenants_list` |
| `POST` | `/api/v1/platform/tenants/` | `platform_tenants_create` |
| `GET` | `/api/v1/platform/tenants/{id}/` | `platform_tenants_retrieve` |
| `PUT` | `/api/v1/platform/tenants/{id}/` | `platform_tenants_update` |
| `PATCH` | `/api/v1/platform/tenants/{id}/` | `platform_tenants_partial_update` |
| `DELETE` | `/api/v1/platform/tenants/{id}/` | `platform_tenants_destroy` |
| `GET` | `/api/v1/platform/tenants/{id}/analytics/` | `platform_tenants_analytics_retrieve` |
| `POST` | `/api/v1/platform/tenants/{id}/set-tier/` | `platform_tenants_set_tier_create` |
| `GET` | `/api/v1/platform/tenants/{id}/subscription/` | `platform_tenants_subscription_retrieve` |
| `POST` | `/api/v1/platform/tenants/{id}/subscription/` | `platform_tenants_subscription_create` |
| `POST` | `/api/v1/platform/tenants/{id}/toggle-status/` | `platform_tenants_toggle_status_create` |
| `GET` | `/api/v1/platform/users/` | `platform_users_list` |
| `POST` | `/api/v1/platform/users/` | `platform_users_create` |
| `GET` | `/api/v1/platform/users/{id}/` | `platform_users_retrieve` |
| `PUT` | `/api/v1/platform/users/{id}/` | `platform_users_update` |
| `PATCH` | `/api/v1/platform/users/{id}/` | `platform_users_partial_update` |
| `DELETE` | `/api/v1/platform/users/{id}/` | `platform_users_destroy` |
| `POST` | `/api/v1/platform/users/{id}/assign-tenant/` | `platform_users_assign_tenant_create` |
| `POST` | `/api/v1/platform/users/{id}/reset-password/` | `platform_users_reset_password_create` |
| `POST` | `/api/v1/platform/users/{id}/toggle-active/` | `platform_users_toggle_active_create` |

### Security Gate Logs (8 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/security/cloakroom/` | `security_cloakroom_retrieve` |
| `POST` | `/api/v1/security/cloakroom/` | `security_cloakroom_create` |
| `POST` | `/api/v1/security/cloakroom/{id}/release/` | `security_cloakroom_release_create_by_id` |
| `GET` | `/api/v1/security/gate-logs/` | `security_gate_logs_retrieve` |
| `POST` | `/api/v1/security/gate-logs/` | `security_gate_logs_create` |
| `GET` | `/api/v1/security/gate-logs/{id}/` | `security_gate_logs_retrieve_by_id` |
| `POST` | `/api/v1/security/gate-logs/{id}/` | `security_gate_logs_create_by_id` |
| `POST` | `/api/v1/security/gate-logs/{id}/exit/` | `security_gate_logs_exit_create_by_id` |

### Shareholder Portal (10 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/shareholder/assets/` | `shareholder_assets_retrieve` |
| `GET` | `/api/v1/shareholder/dividends/` | `shareholder_dividends_list` |
| `GET` | `/api/v1/shareholder/dividends/{id}/` | `shareholder_dividends_retrieve` |
| `GET` | `/api/v1/shareholder/dividends/{id}/voucher-pdf/` | `shareholder_dividends_voucher_pdf_retrieve_by_id` |
| `GET` | `/api/v1/shareholder/financials/` | `shareholder_financials_list` |
| `GET` | `/api/v1/shareholder/financials/{id}/download/` | `shareholder_financials_download_retrieve_by_id` |
| `GET` | `/api/v1/shareholder/profile/` | `shareholder_profile_retrieve` |
| `GET` | `/api/v1/shareholder/reports/` | `shareholder_reports_list` |
| `GET` | `/api/v1/shareholder/reports/{id}/` | `shareholder_reports_retrieve` |
| `GET` | `/api/v1/shareholder/reports/{id}/download/` | `shareholder_reports_download_retrieve_by_id` |

### Spa & Wellness (13 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/spa/appointments/` | `spa_appointments_retrieve` |
| `POST` | `/api/v1/spa/appointments/` | `spa_appointments_create` |
| `PATCH` | `/api/v1/spa/appointments/` | `spa_appointments_partial_update` |
| `GET` | `/api/v1/spa/appointments/{id}/` | `spa_appointments_retrieve_by_id` |
| `POST` | `/api/v1/spa/appointments/{id}/` | `spa_appointments_create_by_id` |
| `PATCH` | `/api/v1/spa/appointments/{id}/` | `spa_appointments_partial_update_by_id` |
| `POST` | `/api/v1/spa/appointments/{id}/folio/` | `spa_appointments_folio_create_by_id` |
| `GET` | `/api/v1/spa/services/` | `spa_services_retrieve` |
| `POST` | `/api/v1/spa/services/` | `spa_services_create` |
| `PATCH` | `/api/v1/spa/services/` | `spa_services_partial_update` |
| `GET` | `/api/v1/spa/services/{id}/` | `spa_services_retrieve_by_id` |
| `POST` | `/api/v1/spa/services/{id}/` | `spa_services_create_by_id` |
| `PATCH` | `/api/v1/spa/services/{id}/` | `spa_services_partial_update_by_id` |

### Transport & Fleet (21 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/transport/drivers/` | `transport_drivers_retrieve` |
| `POST` | `/api/v1/transport/drivers/` | `transport_drivers_create` |
| `GET` | `/api/v1/transport/drivers/{id}/` | `transport_drivers_retrieve_by_id` |
| `POST` | `/api/v1/transport/drivers/{id}/` | `transport_drivers_create_by_id` |
| `GET` | `/api/v1/transport/fleet/` | `transport_fleet_retrieve` |
| `POST` | `/api/v1/transport/fleet/` | `transport_fleet_create` |
| `PATCH` | `/api/v1/transport/fleet/` | `transport_fleet_partial_update` |
| `GET` | `/api/v1/transport/trips/` | `transport_trips_retrieve` |
| `POST` | `/api/v1/transport/trips/` | `transport_trips_create` |
| `PATCH` | `/api/v1/transport/trips/` | `transport_trips_partial_update` |
| `GET` | `/api/v1/transport/trips/{id}/` | `transport_trips_retrieve_by_id` |
| `POST` | `/api/v1/transport/trips/{id}/` | `transport_trips_create_by_id` |
| `PATCH` | `/api/v1/transport/trips/{id}/` | `transport_trips_partial_update_by_id` |
| `POST` | `/api/v1/transport/trips/{id}/dispatch/` | `transport_trips_dispatch_create_by_id` |
| `POST` | `/api/v1/transport/trips/{id}/folio/` | `transport_trips_folio_create_by_id` |
| `GET` | `/api/v1/transport/vehicles/` | `transport_vehicles_retrieve` |
| `POST` | `/api/v1/transport/vehicles/` | `transport_vehicles_create` |
| `PATCH` | `/api/v1/transport/vehicles/` | `transport_vehicles_partial_update` |
| `GET` | `/api/v1/transport/vehicles/{id}/` | `transport_vehicles_retrieve_by_id` |
| `POST` | `/api/v1/transport/vehicles/{id}/` | `transport_vehicles_create_by_id` |
| `PATCH` | `/api/v1/transport/vehicles/{id}/` | `transport_vehicles_partial_update_by_id` |

### Unified Billing & Folios (33 operations)

| Method | Path | Operation ID |
| :--- | :--- | :--- |
| `GET` | `/api/v1/billing/charge-events/` | `billing_charge_events_list` |
| `GET` | `/api/v1/billing/charge-events/{id}/` | `billing_charge_events_retrieve` |
| `GET` | `/api/v1/billing/folios/` | `billing_folios_list` |
| `POST` | `/api/v1/billing/folios/` | `billing_folios_create` |
| `POST` | `/api/v1/billing/folios/night-audit/` | `billing_folios_night_audit_create` |
| `GET` | `/api/v1/billing/folios/{id}/` | `billing_folios_retrieve` |
| `PUT` | `/api/v1/billing/folios/{id}/` | `billing_folios_update` |
| `PATCH` | `/api/v1/billing/folios/{id}/` | `billing_folios_partial_update` |
| `DELETE` | `/api/v1/billing/folios/{id}/` | `billing_folios_destroy` |
| `POST` | `/api/v1/billing/folios/{id}/adjustments/` | `billing_folios_adjustments_create` |
| `POST` | `/api/v1/billing/folios/{id}/charges/` | `billing_folios_charges_create` |
| `POST` | `/api/v1/billing/folios/{id}/charges/{charge_id}/void/` | `billing_folios_charges_void_create` |
| `POST` | `/api/v1/billing/folios/{id}/close/` | `billing_folios_close_create` |
| `POST` | `/api/v1/billing/folios/{id}/generate-invoice/` | `billing_folios_generate_invoice_create` |
| `GET` | `/api/v1/billing/folios/{id}/invoice-pdf/` | `billing_folios_invoice_pdf_retrieve` |
| `POST` | `/api/v1/billing/folios/{id}/payments/` | `billing_folios_payments_create` |
| `POST` | `/api/v1/billing/folios/{id}/void-charge/` | `billing_folios_void_charge_create` |
| `GET` | `/api/v1/billing/gl-export/` | `billing_gl_export_retrieve` |
| `GET` | `/api/v1/folios/` | `folios_list` |
| `POST` | `/api/v1/folios/` | `folios_create` |
| `POST` | `/api/v1/folios/night-audit/` | `folios_night_audit_create` |
| `GET` | `/api/v1/folios/{id}/` | `folios_retrieve` |
| `PUT` | `/api/v1/folios/{id}/` | `folios_update` |
| `PATCH` | `/api/v1/folios/{id}/` | `folios_partial_update` |
| `DELETE` | `/api/v1/folios/{id}/` | `folios_destroy` |
| `POST` | `/api/v1/folios/{id}/adjustments/` | `folios_adjustments_create` |
| `POST` | `/api/v1/folios/{id}/charges/` | `folios_charges_create` |
| `POST` | `/api/v1/folios/{id}/charges/{charge_id}/void/` | `folios_charges_void_create` |
| `POST` | `/api/v1/folios/{id}/close/` | `folios_close_create` |
| `POST` | `/api/v1/folios/{id}/generate-invoice/` | `folios_generate_invoice_create` |
| `GET` | `/api/v1/folios/{id}/invoice-pdf/` | `folios_invoice_pdf_retrieve` |
| `POST` | `/api/v1/folios/{id}/payments/` | `folios_payments_create` |
| `POST` | `/api/v1/folios/{id}/void-charge/` | `folios_void_charge_create` |
