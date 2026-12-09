# OMNI HMOS — Current Architecture

**Audit Baseline Date**: 2026-12-09  
**Framework Stack**: Python 3.14 (Dockerfile targets 3.12-slim) / Django 6.1.1 / Django REST Framework 3.18.1 / SimpleJWT 5.5.1 / Daphne 4.2.3 / Channels 4.3.2 / Celery 5.6.3 / drf-spectacular 0.30.0 / django-unfold 0.111.0.

---

## 1. High-Level System Topology

OMNI HMOS is structured as a Django modular monolith deployed over ASGI (`config/asgi.py`) and WSGI (`config/wsgi.py`), backed by SQLite in development (`db.sqlite3`) and PostgreSQL in production (`psycopg 3.3.5`), with Redis configured for Channels and Celery.

```text
                        +-----------------------------------+
                        |   Clients (React/Vite, Kiosk, WS) |
                        +-----------------+-----------------+
                                          |
                HTTP (/api/v1/*)          |          WebSocket (/ws/*)
          +-------------------------------+-------------------------------+
          v                                                               v
+------------------------------------+                     +--------------------------------+
| Django Middleware Pipeline         |                     | Channels ASGI ProtocolRouter   |
| - CorsMiddleware                   |                     | - AuthMiddlewareStack          |
| - SecurityMiddleware               |                     | - URLRouter -> HMOSGateway     |
| - SessionMiddleware                |                     |   (JWT query/header auth)      |
| - AuthenticationMiddleware         |                     +---------------+----------------+
| - CorrelationIdMiddleware          |                                     |
| - TenantContextMiddleware          |                                     v
+-----------------+------------------+                     +--------------------------------+
                  |                                        | Channel Layer                  |
                  v                                        | - InMemory (dev)               |
+------------------------------------+                     | - RedisChannelLayer (prod)     |
| DRF Layer                          |                     +---------------+----------------+
| - CookieOrBearerJWTAuthentication  |                                     ^
| - RBAC Permissions (common + app)  |                                     |
| - ViewSets / APIViews              |                                     |
| - custom_exception_handler         |                                     |
+-----------------+------------------+                                     |
                  |                                                        |
                  v                                                        |
+------------------------------------+     transaction.on_commit           |
| Domain Services & ORM Layer        |-------------------------------------+
| - TenantScopedModel / Manager      |
| - Services (Reservation, Billing,  |
|   FrontOffice, Payment, OTP, KOT)  |
+-----------------+------------------+
                  |
                  v
+------------------------------------+
| Relational DB (SQLite / Postgres)  |
+------------------------------------+
```

---

## 2. Repository & Package Layout

| Directory / File | Role |
| :--- | :--- |
| `config/` | Root Django project (`settings/base.py`, `development.py`, `production.py`), `urls.py`, `asgi.py`, `wsgi.py`, `celery.py`, `admin_dashboard.py`. |
| `common/` | Shared cross-cutting modules: `context.py` (`ContextVar` tenant/request ID), `exceptions/` (`handler.py`, `middleware.py`), `pagination/standard.py`, `permissions/base.py`, `tenancy/` (`models.py`, `middleware.py`, `context.py`). |
| `apps/accounts/` | Custom `User` model (`UUID` PK, 20 roles), `RegistrationOTP`, dual-mode JWT auth (`CookieOrBearerJWTAuthentication`), OTP registration, tenant switching, user management. |
| `apps/organizations/` | `Organization` tenant entity, subscription tiers (`STARTER`, `PROFESSIONAL`, `ENTERPRISE`), active/suspended lifecycle. |
| `apps/platform_admin/` | Cross-tenant SaaS SuperAdmin control center (`/api/v1/platform/*`), tenant auto-bootstrapping, user administration, MRR/ARR stats. |
| `apps/properties/` | Physical hospitality hierarchy: `Property`, `Building`, `Floor`, and property policy configuration. |
| `apps/rooms/` | `RoomAmenity`, `RoomType`, `Room` (9 operational states), `RatePlan`, `RoomRate`, room status transitions and transfers. |
| `apps/availability/` | Date-keyed `RoomAvailability` matrix, public search, atomic `select_for_update()` inventory locking/release. |
| `apps/guests/` | `GuestProfile` CRM records, VIP flags, ID document metadata, preferences. |
| `apps/reservations/` | `Reservation`, `ReservationRoom`, idempotent booking creation, cancellation, check-in/out actions, contactless `CheckInWizardView`. |
| `apps/frontoffice/` | `StayLog`, `FrontOfficeService` (check-in, check-out, room transfer). |
| `apps/billing/` | `Folio`, `ChargeEvent` (idempotent charges & voiding), `Invoice`, night audit summary, live CSV `GLExportView`. |
| `apps/payments/` | `Payment`, `PaymentRefund`, cumulative row-locked partial/full refunds (`PaymentService`). |
| `apps/operations/` | 12 operational sub-modules (Dining POS, KOT/KDS, Housekeeping, Lost & Found, Maintenance, Fleet/Transport, Spa, Security Gate, Cloakroom, Inventory/PO, Events/Banquets, OTA Channels, HR Attendance) + `OperationalEvent` outbox & `HMOSGatewayConsumer`. |
| `apps/corporate/` | `Region`, `PropertyGroup`, `ExecutiveAssignment`, `ShareholderProfile`, `DividendDistribution`, `FinancialReport`, executive KPIs, board-pack PDFs, shareholder portal. |
| `apps/pricing/` | `DynamicPricingRule`, `DemandBand`, live occupancy demand-band calculation, manual rate overrides. |
| `apps/loyalty/` | `LoyaltyMember`, `GuestReview`, `PromoCampaign`, tier summaries, review responses. |
| `templates/admin/` | Custom Django Unfold `index.html` dashboard template displaying live KPI cards. |
| `tests/` | 7 pytest modules (`43` total tests). |

---

## 3. Core Architectural Mechanisms

### 3.1 Multi-Tenancy Isolation (`common/tenancy/`)
- **Context Storage**: `common/context.py` uses Python `contextvars.ContextVar` (`_current_tenant`, `_current_request_id`) for async/thread safety.
- **Middleware (`TenantContextMiddleware`)**: Inspects `X-Tenant-ID` header (UUID or org `code` slug). For `SUPER_ADMIN` / `is_superuser`, resolves any active organization; for regular users, verifies the requested tenant matches `user.organization`.
- **Base Models (`TenantScopedModel`)**: Combines `UUIDModel`, `TimeStampedModel`, and `SoftDeletableModel` (`is_active=True` default manager). Automatically injects `organization` on `.save()` from `get_current_tenant()`.
- **Managers (`TenantScopedManager`)**: Filters `get_queryset()` by `get_current_tenant()` when set, and provides `.for_user(user)` and `.unscoped()`.

### 3.2 Authentication, OTP & RBAC
- **Dual-Mode Auth (`CookieOrBearerJWTAuthentication`)**: Reads `Authorization: Bearer <token>` first, falling back to HttpOnly `access_token` cookie.
- **Registration OTP (`OTPService`)**: Supports `email` (Django `send_mail`) and `phone` (Twilio REST or dev console log). Uses HMAC-SHA256 hashed 6-digit codes, 30s cooldown, 10m expiry, 5-attempt lockout, and single-use `verification_token` UUIDs (15m TTL) or inline OTP verification.
- **RBAC (`common/permissions/base.py`)**: 20 roles on `User.ROLE_CHOICES`. Enforced via `IsSuperAdmin`, `IsOrganizationAdmin`, `IsShareholderReadOnly` (restricting `SHAREHOLDER` to `SAFE_METHODS`), `IsPropertyStaffOrAdmin`, and department permissions (`IsDiningStaff`, `IsHousekeepingStaff`, `IsMaintenanceStaff`, `IsSecurityStaff`, `IsTransportStaff`, `IsSpaStaff`). Platform admin routes use `IsILAPlatformSuperAdmin` (`is_superuser=True`).

### 3.3 Transactional Concurrency & Event Outbox
- **Inventory Locking**: `ReservationService.create_reservation` wraps availability record initialization and `AvailabilityService.lock_inventory` (`select_for_update()`) inside `transaction.atomic()`.
- **Refund Concurrency**: `PaymentService.process_refund` locks the `Payment` row (`select_for_update()`) inside `transaction.atomic()` to prevent cumulative refunds from exceeding `payment.amount`.
- **Durable Event Outbox**: `OperationalEventService.emit` allocates a per-organization monotonic `sequence_number` under `select_for_update()`, persists `OperationalEvent`, and dispatches to Channels groups inside `transaction.on_commit(...)`. Clients replay missed events via `GET /api/v1/kot/events/?since=<seq>`.

### 3.4 Configuration & Async Runtime
- **Settings Split**: `config/settings/base.py`, `development.py` (`DEBUG=True`, `CORS_ALLOW_ALL_ORIGINS=True`, `InMemoryChannelLayer`), and `production.py` (`SECURE_SSL_REDIRECT`, HSTS, `RedisChannelLayer`).
- **Celery (`config/celery.py`)**: Configured against `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` with a Redis RESP2 compatibility patch and `autodiscover_tasks()`, though no app currently defines `tasks.py`.
- **Exception Envelope (`common/exceptions/handler.py`)**: Normalizes DRF errors into `{ "success": false, "error": { "code", "message", "details" }, "meta": { "request_id", "timestamp" } }`.
