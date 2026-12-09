# OMNI HMOS — Comprehensive Architecture Audit & Restructuring Plan

**Audit Date**: 2026-12-09  
**Scope**: Full inspection of `apps/`, `common/`, `config/`, `templates/`, `tests/`, migrations, and configuration without modifying application code.

---

## 1. Executive Summary

OMNI HMOS has a solid functional foundation—covering PMS reservations, atomic inventory locking, unified folios, partial refunds, persistent operations, an outbox-backed WebSocket gateway, and OTP-verified registration—and all **43 baseline tests pass**. However, rapid feature growth has introduced **critical multi-tenant isolation gaps**, **inter-app circular dependencies**, **oversized monolithic files** (`operations/views.py` at 1,203 lines, `operations/models.py` at 1,018 lines), **silent logic bugs** (such as `RevenueMixView` filtering invalid `ChargeEvent` values and `RoomViewSet` referencing `base_rate` instead of `base_price`), **201 OpenAPI/deploy check warnings**, and **1 unmigrated database constraint**.

---

## 2. Findings by Severity

### CRITICAL Issues

| ID | Category | Finding & Location | Impact |
| :--- | :--- | :--- | :--- |
| **C-01** | Tenancy / Security | **`TenantContextMiddleware` runs before DRF JWT authentication** (`config/settings/base.py:62-73`, `common/tenancy/middleware.py:34-43`). Because `AuthenticationMiddleware` only inspects Django sessions, `request.user` is `AnonymousUser` for Bearer/JWT-cookie API requests. `TenantContextMiddleware` exits early without validating `X-Tenant-ID` or calling `set_current_tenant(tenant)`. | `TenantScopedManager` receives `get_current_tenant() == None` and returns all tenants' records on unscoped `.objects` queries; `X-Tenant-ID` spoofing/enforcement is bypassed at middleware level for JWT requests. |
| **C-02** | Cross-Tenant IDOR | **Unscoped `.objects.get()` / `.filter()` lookups bypass `.for_user()`** across core operational endpoints: `FrontOfficeViewSet` (`apps/frontoffice/views.py:58-59, 83, 103-104`), `PaymentViewSet.create` (`apps/payments/views.py:62`), `RoomViewSet.transfer` (`apps/rooms/views.py:173`), `ReservationViewSet.create` & `digital_check_in_collection` (`apps/reservations/views.py:101-143, 313`), and `DynamicPricingViewSet.set_override` (`apps/pricing/views.py:52-82`). | An authenticated staff user in Organization A can access, charge, pay, check in/out, transfer, or override pricing for properties, rooms, guests, reservations, or folios belonging to Organization B—or trigger unhandled `DoesNotExist` 500 errors. |
| **C-03** | Security / Auth | **Global unscoped `CheckInWizardView`** (`apps/reservations/wizard_views.py:31-42`) uses `AllowAny` and checks in any reservation across all tenants solely by `confirmation_code`, with no guest identity verification (email/last name), tenant context, or rate limiting. | Unauthenticated callers who guess or enumerate a confirmation code can mark any reservation `IN_HOUSE` and occupy rooms across any tenant. |
| **C-04** | Cross-Tenant Fallback | **Unsafe `.first()` / `.all()` tenant fallbacks** when organization context is missing: `DynamicPricingViewSet.get_queryset` falls back to `.all()` (`apps/pricing/views.py:27`); `ReservationViewSet.create`, `BuildingViewSet`, `FloorViewSet`, `RoomTypeViewSet`, `RoomViewSet`, `OrganizationViewSet.switch_plan`, and `DynamicPricingViewSet.set_override` fall back to `Property.objects.first()` / `Organization.objects.first()` / `RoomType.objects.first()`. | Users without an organization (or malformed contexts) can mutate or read another organization's records. |

---

### HIGH Issues

| ID | Category | Finding & Location | Impact |
| :--- | :--- | :--- | :--- |
| **H-01** | Authorization | **Missing property-level isolation**: No user-to-property assignment model or permission filter exists (`apps/operations/consumers.py:182`, `common/permissions/base.py`, `apps/properties/`, `apps/reservations/`, `apps/frontoffice/`, `apps/billing/`). | Any property-level staff (`FRONT_DESK`, `HOUSEKEEPING`, `PROPERTY_MANAGER`) in Property A can read and mutate all other properties inside the same organization, violating Global Rule 11. |
| **H-02** | Permissions | **Overly permissive `IsAuthenticated` on privileged endpoints**: `LoyaltyViewSet` (`apps/loyalty/views.py:9`) and `DynamicPricingViewSet` (`apps/pricing/views.py:13`) only require `IsAuthenticated`, and `GLExportView` wasn't tested against `GUEST` roles. | Any `GUEST` or non-management user can create promo campaigns, respond to reviews, or set manual pricing overrides. |
| **H-03** | Security / Auth | **Password policy & token revocation gaps**: `ChangePasswordView` (`apps/accounts/views.py:204`), `UserViewSet.reset_password` (`411`), and `PlatformUserViewSet.reset_password` (`apps/platform_admin/views.py:173`) only check `len < 6` instead of `validate_password()`; `PlatformUserViewSet.create` (`140`) defaults missing passwords to `'Password123!'`; `LogoutView` does not blacklist refresh tokens (`BLACKLIST_AFTER_ROTATION: False` in `config/settings/base.py:175`); `SECRET_KEY` has an insecure fallback (`base.py:16`). | Weak passwords accepted, predictable default credential risk, and inability to revoke compromised JWT refresh tokens on logout. |
| **H-04** | Logic / Data Bug | **Broken queries in `RevenueMixView` & `RoomViewSet`**: `RevenueMixView` (`apps/corporate/views.py:212-219`) filters `ChargeEvent` by `status='ACTIVE'` and `source in ('ROOM', 'RESTAURANT', ...)` instead of `ChargeEvent.STATUS_CHOICES` (`'POSTED'`) and `SOURCE_CHOICES` (`'ROOM_RATE'`, `'POS_RESTAURANT'`); `RoomViewSet.perform_create` (`apps/rooms/views.py:135`) passes `base_rate=250.00` instead of `base_price` to `RoomType.objects.create()`. | `RevenueMixView` always returns `$0` revenue; `RoomViewSet` room-type fallback crashes with `TypeError`. |
| **H-05** | Database Integrity | **Unmigrated constraint & missing DB constraints**: `apps/reservations/models.py` has unmigrated `unique_reservation_per_property_idempotency`; `Payment` (`apps/payments/models.py:48`) lacks a unique constraint on `(property, idempotency_key)` and lacks `select_for_update()` on `record_payment`; `RoomAmenityViewSet` (`apps/rooms/views.py:55`) is globally mutable across all tenants. | Migration check fails; concurrent duplicate payment requests can double-charge; one tenant can alter shared amenities. |
| **H-06** | Architecture / Coupling | **Circular dependencies across 4 app pairs** (`accounts <-> organizations`, `billing <-> payments`, `frontoffice <-> reservations`, `frontoffice <-> rooms`) plus `common.tenancy.middleware` importing `apps.organizations.models`. | Tight coupling prevents independent module testing/evolution and risks import-order failures. |
| **H-07** | Maintainability | **Oversized monolithic files & misplaced business/serializer code**: `apps/operations/views.py` (1,203 lines), `apps/operations/models.py` (1,018 lines), `apps/accounts/views.py` (541 lines), `apps/corporate/views.py` (488 lines); serializers embedded inside `views.py` in `reservations`, `billing`, `properties`, `rooms`, `organizations`, `frontoffice`, `guests`, `corporate`. | Violates Single Responsibility Principle and makes maintenance, code review, and OpenAPI annotation difficult. |

---

### MEDIUM Issues

| ID | Category | Finding & Location | Impact |
| :--- | :--- | :--- | :--- |
| **M-01** | Performance | **N+1 queries in analytics, serialization, and tenancy**: `OccupancyTrendView` executes up to 120 queries per call (`6 months * 10 properties * 2 queries`); `CorporateKPIView`, `PropertyComparisonView`, `ShareholderAssetsView`, `FolioSerializer.get_room_number`, `serialize_dining_table`, `serialize_purchase_order`, `OrganizationSerializer`, and `PlatformTenantSerializer` all execute per-item queries in loops. | Severe latency degradation as property, reservation, and order counts grow. |
| **M-02** | Performance / API | **Unpaginated list endpoints in `operations`, `corporate`, `pricing`, `loyalty`**: Custom `APIView` endpoints and `DynamicPricingViewSet` (`pagination_class = None`) return unbounded arrays without pagination. | Risk of memory exhaustion and slow responses on high-volume tables (`KOTTicket`, `HousekeepingTask`, `StockItem`, `SecurityGateLog`). |
| **M-03** | API / OpenAPI | **201 `drf_spectacular` warnings/errors on `check --deploy`** and **stale `schema.yml`**: Missing `OpenApiAuthenticationExtension` for `CookieOrBearerJWTAuthentication`, missing `serializer_class`/`@extend_schema` on `APIView`s, duplicate `PaymentSerializer` schema component, and 15+ duplicate URL registrations causing `operationId` collisions. | Swagger/ReDoc documentation is incomplete/inaccurate and client codegen from OpenAPI breaks. |
| **M-04** | Data Modeling | **Temporal fields stored as `CharField`** in `apps/operations/models.py` (`SpaAppointment.scheduled_datetime`, `SecurityGateLog.entry_time`/`exit_time`, `BanquetEvent.start_date`/`end_date`, `OTAChannel.last_sync_at`, `StaffAttendance.clock_in_time`), and `Reservation.status` mixes `'IN_HOUSE'` and `'CHECKED_IN'` inconsistently across `admin_dashboard.py` vs `ReservationViewSet` vs `FrontOfficeService`. | Prevents proper SQL date/time filtering, sorting, and timezone handling; causes status mismatches across reports. |
| **M-05** | Maintainability / Contracts | **Inconsistent API response shapes**: Mix of `{ success, data }`, `{ success, <resource> }`, DRF `{ count, next, previous, results }`, and raw `[...]` arrays across endpoints; `FRONTEND_CONNECTION_GUIDE.md` expects `{ success, data }` unwrapping. | Increases frontend adapter complexity and risk of UI parsing errors. |
| **M-06** | Completeness | **No persistent AuditLog model & broken raw PDF generation**: `PlatformAuditLogViewSet` fabricates logs from `created_at`/`date_joined` with hardcoded `ip_address='127.0.0.1'`; PDF endpoints (`invoice_pdf`, `ExportBoardPackView`, `ShareholderDividendVoucherView`, `ShareholderFinancialDownloadView`) concatenate raw `%PDF-1.4` bytes with static `xref` offsets and hardcoded `/Length` on vouchers. | Non-compliant audit trail for enterprise SaaS and fragile PDF output on dynamic text lengths. |
| **M-07** | Infrastructure | **Unused Celery setup & blocking WebSocket emission**: `config/celery.py` and `django-celery-beat` are configured, yet zero `tasks.py` modules exist; `OperationalEventService` calls `async_to_sync(channel_layer.group_send)` synchronously in the HTTP request thread (`on_commit`). | Long-running tasks (night audit, email/SMS OTP, OTA sync) execute synchronously in HTTP workers. |

---

### LOW Issues

| ID | Category | Finding & Location | Impact |
| :--- | :--- | :--- | :--- |
| **L-01** | Cleanup / Duplication | **Duplicated code & trivial wrappers**: `common/tenancy/context.py` merely re-exports `common/context.py`; `OrganizationViewSet.create` duplicates admin creation in `PlatformTenantCreateSerializer`; `apps/corporate/views.py` has unused `Count, Q, F` imports. | Extra maintenance surface and confusion over canonical helpers. |
| **L-02** | Compatibility / Config | **Django 7.0 & Python 3.16 deprecation warnings**, plus `Dockerfile` specifies `python:3.12-slim` while local `env` runs Python `3.14.3` (and pytest outputs `OmniHospitalManagementFronted` junction/symlink paths for 2 test files). | Future upgrade friction and environment discrepancy between dev and container builds. |
| **L-03** | Testing | **Test coverage gaps**: Zero tests for JWT auth + `TenantContextMiddleware` together, property-level isolation, cross-tenant IDOR on object IDs, `Billing` voiding, `CheckInWizardView`, `Corporate`/`Shareholder` logic accuracy, `HMOSGatewayConsumer` WebSockets, or PostgreSQL-specific constraints. | High-risk security and concurrency paths lack regression coverage. |

---

## 3. Prioritized Restructuring Plan (Modular Monolith Roadmap)

Designed to preserve 100% API backward compatibility and existing database records while transforming the codebase into a clean, secure modular monolith:

1. **Segment 02 — Database Integrity, Migration Sync & Schema Normalization**
   - Generate and validate migration for `unique_reservation_per_property_idempotency` (safely handling any duplicate data constraints).
   - Add missing idempotency unique constraints on `Payment(property, idempotency_key)` and normalize inconsistent status/field usages without breaking existing records.

2. **Segment 03 — Security Hardening, JWT+Tenancy Middleware & Property-Level Isolation**
   - Fix `TenantContextMiddleware` + JWT resolution order (resolve JWT user or integrate tenant validation cleanly in DRF authentication/permissions + middleware) and support `omni_tenant_id` cookie alongside `X-Tenant-ID`.
   - Eliminate all unscoped `.objects.get()` / `.first()` / `.all()` IDOR vulnerabilities (`frontoffice`, `payments`, `reservations`, `rooms`, `pricing`, `loyalty`, `CheckInWizardView`).
   - Implement explicit property-level assignment/scoping (`UserPropertyAssignment` or M2M + `IsPropertyAuthorized` permission) and enforce `validate_password()`, role checks on `Pricing`/`Loyalty`, and refresh token blacklisting on logout.

3. **Segment 04 — Break Circular Dependencies & Restructure Domain Boundaries**
   - Split `apps/operations/` (1,203-line `views.py` and 1,018-line `models.py`) into focused sub-packages (`dining/`, `housekeeping/`, `maintenance/`, `transport/`, `inventory/`, `facilities/`, `realtime/`).
   - Extract serializers out of `views.py` into dedicated `serializers.py` and domain logic into `services.py` across `accounts`, `reservations`, `billing`, `corporate`, `rooms`, `properties`, and `organizations`.
   - Break the 4 circular app dependencies (`accounts <-> organizations`, `billing <-> payments`, `frontoffice <-> reservations`, `frontoffice <-> rooms`) via clean domain service interfaces / shared kernel abstractions, and decouple `common/` from `apps.organizations`.

4. **Segment 05 — Business Logic Bug Fixes, Performance Optimization & Pagination**
   - Fix `RevenueMixView` (`POSTED` / `ROOM_RATE` / `POS_RESTAURANT` enums) and `RoomViewSet.perform_create` (`base_price`).
   - Eliminate N+1 queries using `select_related`, `prefetch_related`, `annotate(Count/Sum/Avg)` across `corporate`, `organizations`, `platform_admin`, `billing`, and `operations`.
   - Add consistent pagination where safe without breaking frontend contracts, and replace fabricated `PlatformAuditLogViewSet` with a real `AuditLog` model.

5. **Segment 06 — OpenAPI Schema Hygiene, Async Celery Tasks & Production Hardening**
   - Add `OpenApiAuthenticationExtension` for `CookieOrBearerJWTAuthentication`, rename duplicate `PaymentSerializer`, add `@extend_schema` / `serializer_class` to eliminate all 201 `drf_spectacular` warnings, and regenerate `schema.yml`.
   - Offload email/SMS OTP, night audit, and real-time event fan-out to Celery tasks where appropriate, fix dynamic PDF generation, and expand automated test coverage (including JWT middleware, IDOR, property isolation, and WebSocket tests).
