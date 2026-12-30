# OMNI HMOS Backend — Project Progress Tracker

This document tracks the segment-by-segment restructuring and improvement of the Omni Hospitality Management Operating System (OMNI HMOS) backend into a production-grade modular monolith.

## Segment Status Overview

| Segment     | Title                                                   | Status    | Notes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ----------- | ------------------------------------------------------- | --------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Segment 00  | Global Instructions & Progress Setup                    | Completed | Created `AGENTS.md` and `docs/PROJECT_PROGRESS.md`; validated baseline Django checks and migrations.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Segment 01  | Complete Codebase Audit                                 | Completed | Audited full codebase, DB schema (64 models), API routes, dependencies, security/IDOR risks, and baseline tests (`43/43` passed). Created 6 audit deliverables.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| Segment 02  | Project Structure & Modular Architecture                | Completed | Modularized `apps/operations` internally, extracted serializers/selectors across 9 apps, added `api/v1/` and `common/` modules, created target architecture & restructuring plan (`43/43` passed).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| Segment 03  | Core Infrastructure & Database Architecture             | Completed | Added `env.py`, `testing.py`, `common/logging.py`, `common/auditing/`, exception/validator/base-model improvements, safe DB constraints/indexes & migrations (`billing`, `payments`, `reservations`), query optimizations, and ERD/migration/core infra docs (`43/43` passed in `6.76s`).                                                                                                                                                                                                                                                                                                                                                                                              |
| Segment 04  | Multi-Tenancy and Property Isolation                    | Completed | Strengthened JWT/cookie `TenantContextMiddleware` with `ContextVar` org+property scoping, added `User.assigned_properties` (`accounts.0003`), created `access.py`/`cache.py`/`tasks.py`/`common.storage`, fixed WebSocket UUID auth & view/serializer IDORs, wrote `MULTI_TENANCY_AND_ISOLATION.md` & `tests/test_property_isolation.py` (`51/51` passed in `7.06s`).                                                                                                                                                                                                                                                                                                                  |
| Segment 05  | Authentication and User Management                      | Completed | Enabled JWT refresh rotation + blacklisting, `token_version` session revocation, cookie CSRF double-submit + CORS headers, OTP password reset, password policy enforcement, no-secret SMS logging, enriched frontend user context, Mermaid docs, and 7 new auth/OTP security tests (`58/58` passed in `9.71s`).                                                                                                                                                                                                                                                                                                                                                                        |
| Segment 06  | Enterprise RBAC and Authorization                       | Completed | Built centralized default-deny policy engine (`common/permissions/policy.py`), added backward-compatible `UserRoleAssignment` (`accounts.0005`), tightened resource/department/action/object RBAC across all domain views, exposed `/api/v1/auth/permissions/` matrix, wrote `PERMISSION_MATRIX.md`, and verified `64/64` tests passing (`11.73s`).                                                                                                                                                                                                                                                                                                                                    |
| Segment 07  | SaaS Platform and Subscription Management               | Completed | Added configurable `SubscriptionPlan`, `OrganizationSubscription`, `SubscriptionBillingRecord` (`organizations.0002`), persisted `PlatformAuditLog` (`platform_admin.0001`), real MRR/ARR calculation (zero fake pricing), module/limit/downgrade enforcement, suspended/expired tenant blocking with `ORG_ADMIN` recovery & `SUPER_ADMIN` exceptions, live health probes, `SAAS_PLATFORM_AND_SUBSCRIPTIONS.md`, and `68/68` tests passing (`13.83s`).                                                                                                                                                                                                                                 |
| Segment 08  | Core Property Management System                         | Completed | Added centralized reservation/room state machines (`common/pms_states.py`), non-negative & capacity DB check constraints (`availability.0002`, `rooms.0003`), two-layer atomic `select_for_update` + `F()` locking, group bookings, atomic modification re-locking, automatic checkout->housekeeping turnover task handoff, Guest ID document masking, `CORE_PMS_LIFECYCLE.md`, and `72/72` tests passing (`14.56s`).                                                                                                                                                                                                                                                                  |
| Segment 09  | Unified Billing and Financial Architecture              | Completed | Added Decimal currency & `ROUND_HALF_UP` rounding (`common/finance/`), `DepartmentBillingService`, `DISCOUNT`/`ADJUSTMENT`/`TAX`/`TRANSPORT` sources (`billing.0003`), role-restricted `/adjustments/`, `/generate-invoice/`, `/payments/split/`, atomic row-locked charge/payment/refund services, HTTP financial immutability (`405`), Night Audit aggregation, double-entry GL CSV export with refunds/tax/discounts, `BILLING_AND_FINANCIAL_ARCHITECTURE.md`, and `78/78` tests passing (`14.86s`).                                                                                                                                                                                |
| Segment 10A | Restaurant POS and Kitchen Management                   | Completed | Split dining & kitchen models/serializers/selectors/services/views/permissions inside `apps/operations`, added property scoping & `billed_charge_event` tracking (`operations.0003`), implemented `DiningTableService`/`MenuService`/`DiningOrderService`/`KitchenService` with status state machines, multi-station KOT routing & item-to-order status rollup, duplicate-billing guards, `dining_`/`kot_` WebSocket channel authorization, and `81/81` tests passing (`16.25s`).                                                                                                                                                                                                      |
| Segment 10B | Housekeeping and Maintenance                            | Completed | Separated housekeeping & maintenance serializers/selectors/services/views, added property scoping & `blocks_room` tracking (`operations.0004`), enforced `HOUSEKEEPING_STATUS_TRANSITIONS`/`MAINTENANCE_STATUS_TRANSITIONS`, action-level `assign`/`claim_lost_found` RBAC, `validate_room_assignable` across reservations/frontoffice/rooms/housekeeping, maintenance->DIRTY->housekeeping handoff, and `84/84` tests passing (`17.12s`).                                                                                                                                                                                                                                             |
| Segment 10C | Transport, Security and Cloakroom                       | Completed | Split transport, security, and cloakroom serializers/selectors/services/views, added property/vendor/billing/audit fields (`operations.0005`), implemented `TransportService`/`SecurityGateService`/`CloakroomService` with dispatch/status state machines and duplicate-free folio billing, masked visitor/guest PII for non-PII-cleared roles, added `cloakroom` & `dispatch`/`manage_fleet`/`bill_folio` RBAC, `transport_`/`security_` WebSocket auth, and `86/86` tests passing (`19.60s`).                                                                                                                                                                                       |
| Segment 10D | Inventory and Procurement                               | Completed | Added non-negative stock DB check constraints & `StockMovement.idempotency_key` (`operations.0006`), extracted `serializers/inventory.py`, `selectors/inventory.py`, `services/inventory.py` (`InventoryService` + `ProcurementService`), `views/inventory.py`, atomic `F()` stock updates & Goods Receipt workflow, departmental `consume` action RBAC, `inventory_` WebSocket auth, `INVENTORY_AND_PROCUREMENT.md`, and `89/89` tests passing (`20.63s`).                                                                                                                                                                                                                            |
| Segment 10E | Spa, Banquets and Event Management                      | Completed | Added guest & `billed_charge_event` links (`operations.0007`), extracted `serializers/spa_banquets.py`, `selectors/spa_banquets.py`, `services/spa_banquets.py` (`SpaServiceManager`/`SpaAppointmentService`/`BanquetVenueService`/`BanquetEventService`), `views/spa_banquets.py`, therapist & venue conflict prevention, date/capacity validation, duplicate-safe folio billing, `spa_`/`events_` WebSocket auth, `SPA_AND_EVENTS.md`, and `91/91` tests passing (`38.36s`).                                                                                                                                                                                                         |
| Segment 10F | OTA Channels and Human Resources                        | Completed | Extended `OTAChannel`/`ChannelMapping` & `StaffAttendance` (`operations.0008`), extracted `channels_hr.py` serializers/selectors/views & `services/channels.py`/`hr.py`, separated external OTA adapter boundary (`501 EXTERNAL_INTEGRATION_NOT_CONFIGURED` instead of fake sync), enforced property/rate-plan mapping validation & HR attendance transitions/PII masking/reporting, deduplicated `parse_decimal`, removed unused `selectors/operations.py`, wrote `OPERATIONS_DEPENDENCIES.md`, and verified `95/95` tests passing (`42.59s`).                                                                                                                                        |
| Segment 11  | Real-Time Communication and Event Architecture          | Completed | Upgraded `OperationalEvent` transactional outbox (`operations.0009`), added `Organization` row lock sequence allocation (`has_select_for_update`), idempotency, recursive PII/secret redaction, retry/dead-letter tracking, Celery tenant-scoped outbox/KPI tasks (`apps/operations/tasks.py`), room status & frontoffice/executive event emission, multi-mode WS auth (`Cookie`/`Bearer`/`Subprotocol`/query-policy + `token_version` revocation), origin validation (`AllowedHostsOriginValidator`), production Redis/Celery safeguards, generalized `/api/v1/events/replay/` & `/api/v1/events/ack/`, `REALTIME_AND_EVENT_ARCHITECTURE.md`, and `101/101` tests passing (`27.77s`). |
| Segment 12  | Corporate Governance, Shareholders, Pricing and Loyalty | Completed | Added `ShareholderProfile.authorized_properties` & DB check constraints (`corporate.0003`, `pricing.0002`, `loyalty.0002`), separated selectors/services/serializers/views across `corporate`, `pricing`, and `loyalty`, unified canonical Occupancy/ADR/RevPAR/RevenueMix formulas (fixing `POSTED` `ChargeEvent` & `PaymentRefund` filters, removing fake `0.42` GOPPAR & fake pricing pace strings), added deterministic rule priority/conflict resolution, strict shareholder perimeter & certified-only downloads, loyalty validations & empty states, `CORPORATE_PRICING_LOYALTY.md`, and verified `105/105` tests passing (`26.75s`).                                           |
| Segment 13  | API Standardization and Frontend Integration            | Completed | Built `common/openapi.py` (`CookieOrBearerJWTAuthenticationScheme` + `HMOSAutoSchema` domain tags, `X-Tenant-ID`/`X-Property-ID` parameters, unique operationIds, APIView defaults), annotated path parameters & `SerializerMethodField` return types across views/serializers, standardized DRF ISO-8601 & Spectacular settings, regenerated `schema.yml` (`0` errors, `3` enum-name notices across `264` paths), updated `FRONTEND_CONNECTION_GUIDE.md` & generated `API_STANDARDIZATION_AND_FRONTEND_CONTRACTS.md`, added `tests/test_api_contracts_and_schema.py`, and verified `109/109` tests passing (`29.79s`).                                                                |
| Segment 14  | Final Security Audit, Testing and Production Readiness  | Completed | Hardened mass-assignment (`Property`, `GuestProfile`, `Room`), configured DRF `AnonRateThrottle`/`UserRateThrottle`/`ScopedRateThrottle`, added `validate_uploaded_file`, switched `Dockerfile` to Daphne ASGI & added `docker-compose.yml` + `/api/v1/ready/`, completed all 12 final documentation deliverables, and verified `113/113` tests passing (`0` errors in `check`/`makemigrations`/`schema.yml`). Staging PostgreSQL/Redis integration & CVE scan remain gated pre-go-live.                                                                                                                                                                                               |

---

## Segment Logs

### Segment 00 — Global Instructions & Progress Setup

- **Date**: 2026-12-09
- **Summary**:
  - Established permanent project governance rules and Segment Completion Protocol in `AGENTS.md`.
  - Created `docs/PROJECT_PROGRESS.md` for ongoing segment tracking.
  - Made no architectural or code restructuring changes (per instructions).
- **Files Created**:
  - `AGENTS.md`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: Detected an existing pre-existing pending migration in `reservations` (`Add constraint unique_reservation_per_property_idempotency on model reservation`). Left untouched since architectural restructuring has not started.
- **Remaining Risks / Notes**:
  - Pre-existing unmigrated constraint in `apps/reservations/models.py` (`unique_reservation_per_property_idempotency`) to be addressed in an upcoming segment.
- **Next Action**: Completed in Segment 01.

---

### Segment 01 — Complete Codebase Audit

- **Date**: 2026-12-09
- **Summary**:
  - Inspected full repository structure, 15 `apps.*` packages, `common/`, `config/`, 64 database models, migrations, API routes, WebSocket consumers, Celery config, and 7 pytest test files.
  - Executed baseline validation (`manage.py check`, `manage.py check --deploy --settings=config.settings.production`, `showmigrations`, `makemigrations --check --dry-run`, and `pytest -v`).
  - Documented architecture, dependency cycles, schema, API inventory, baseline test results, and prioritized restructuring plan without modifying application code.
- **Files Created**:
  - `docs/architecture/CURRENT_ARCHITECTURE.md`
  - `docs/architecture/ARCHITECTURE_AUDIT.md`
  - `docs/architecture/MODULE_DEPENDENCIES.md`
  - `docs/database/CURRENT_DATABASE_SCHEMA.md`
  - `docs/api/CURRENT_API_INVENTORY.md`
  - `docs/testing/BASELINE_TEST_REPORT.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py check --deploy --settings=config.settings.production`: `201` `drf_spectacular` warnings/errors (`0` silenced).
  - `manage.py showmigrations`: All existing migrations applied (`[X]`).
  - `manage.py makemigrations --check --dry-run`: Detected pre-existing pending migration in `reservations` (`unique_reservation_per_property_idempotency`).
  - `pytest -v`: **43 passed, 0 failed, 3 warnings in 53.25s**.
- **Key Risks Identified**:
  - **Critical**: `TenantContextMiddleware` executes before DRF JWT auth; cross-tenant IDOR via unscoped `.objects.get()`/`.first()` in `frontoffice`, `payments`, `reservations`, `rooms`, `pricing`, `CheckInWizardView`.
  - **High**: Missing property-level isolation, weak/hardcoded password checks & missing token blacklisting, `RevenueMixView` & `RoomViewSet` field/choice bugs, 4 circular app dependency pairs, monolithic `operations` files (`1,203` / `1,018` lines), unmigrated `reservations` constraint.
- **Next Action**: Completed in Segment 02.

---

### Segment 02 — Project Structure and Modular Architecture

- **Date**: 2026-12-09
- **Summary**:
  - Defined logical target architecture (`docs/architecture/TARGET_ARCHITECTURE.md`) and phased restructuring plan (`docs/architecture/RESTRUCTURING_PLAN.md`) distinguishing safe structural changes from risky physical cross-app model moves.
  - Safely modularized `apps/operations` internally into `models/`, `serializers/`, `services/`, `views/`, `selectors.py`, and `events.py` while preserving `app_label='operations'`, DB table names, and migration history.
  - Extracted dedicated `serializers.py` modules across `organizations`, `properties`, `rooms`, `guests`, `frontoffice`, `reservations` (+ `selectors.py`), `billing`, `payments`, and `corporate`.
  - Created centralized `api/v1/urls.py` gateway (mounted from `config/urls.py`) and shared `common/{middleware,constants,validators,events}` modules.
- **Files Created**:
  - `api/__init__.py`, `api/v1/__init__.py`, `api/v1/urls.py`
  - `common/middleware/__init__.py`, `common/constants/__init__.py`, `common/validators/__init__.py`, `common/events/__init__.py`
  - `apps/operations/models/{__init__,dining,housekeeping,maintenance,transport,inventory,spa,security,banquets,channels,hr,events}.py`
  - `apps/operations/serializers/{__init__,dining,housekeeping,facilities}.py`
  - `apps/operations/services/{__init__,base,dining,events,housekeeping,inventory}.py`
  - `apps/operations/views/{__init__,helpers,dining,housekeeping,maintenance_transport,facilities}.py`
  - `apps/operations/selectors.py`, `apps/operations/events.py`
  - `serializers.py` in `organizations`, `properties`, `rooms`, `guests`, `frontoffice`, `reservations`, `billing`, `payments`, `corporate`; `selectors.py` in `reservations`
  - `docs/architecture/TARGET_ARCHITECTURE.md`, `docs/architecture/RESTRUCTURING_PLAN.md`
- **Files Removed (Replaced by Modular Packages)**:
  - `apps/operations/models.py`, `apps/operations/serializers.py`, `apps/operations/services.py`, `apps/operations/views.py`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations operations --check --dry-run`: `No changes detected in app 'operations'`
  - `manage.py makemigrations --check --dry-run`: Only the pre-existing `reservations` constraint (`unique_reservation_per_property_idempotency`) reported; zero new schema drift.
  - URL check: Preserved all `233` clean API routes.
  - `pytest -v`: **43 passed, 0 failed, 3 warnings in 89.88s**.
- **Next Action**: Completed in Segment 03.

---

### Segment 03 — Core Infrastructure and Database Architecture

- **Date**: 2026-12-09
- **Summary**:
  - Separated Django settings into `base.py`, `development.py`, `testing.py`, and `production.py` with centralized environment validation (`config/settings/env.py`) and deploy checks (`hmos.W001–W003`).
  - Added structured context-aware logging (`common/logging.py`), structured auditing (`common/auditing/__init__.py`), shared validators (`common/validators/__init__.py`), and hardened `SoftDeletableModel`, `TenantScopedQuerySet`, `CorrelationIdMiddleware`, and `custom_exception_handler` (handling `DjangoValidationError` and `ObjectDoesNotExist`).
  - Added safe database constraints and composite indexes (`Reservation` idempotency + checkout-after-checkin check constraint, `Payment` idempotency + positive-amount checks + composite index, `Folio` composite index) and applied migrations cleanly.
  - Optimized queries (`annotate`, `select_related`, `prefetch_related`, `Prefetch`) across `organizations`, `platform_admin`, `reservations`, `frontoffice`, `billing`, `payments`, `rooms`, and `operations`.
- **Files Created**:
  - `config/settings/env.py`, `config/settings/testing.py`
  - `common/logging.py`, `common/auditing/__init__.py`
  - `apps/billing/migrations/0002_folio_billing_fol_propert_76b82c_idx.py`
  - `apps/payments/migrations/0002_payment_payments_pa_propert_fffbc7_idx_and_more.py`
  - `apps/reservations/migrations/0002_reservation_unique_reservation_per_property_idempotency_and_more.py`
  - `docs/database/DATABASE_ERD.md`, `docs/database/MIGRATION_PLAN.md`, `docs/architecture/CORE_INFRASTRUCTURE.md`
- **Files Modified**:
  - `config/settings/base.py`, `config/settings/production.py`, `pytest.ini`
  - `common/context.py`, `common/tenancy/context.py`, `common/tenancy/models.py`, `common/exceptions/handler.py`, `common/exceptions/middleware.py`, `common/validators/__init__.py`
  - `apps/reservations/models.py`, `apps/reservations/views.py`
  - `apps/payments/models.py`, `apps/payments/services.py`, `apps/payments/views.py`
  - `apps/billing/models.py`, `apps/billing/services.py`, `apps/billing/views.py`
  - `apps/organizations/views.py`, `apps/organizations/serializers.py`
  - `apps/platform_admin/views.py`, `apps/platform_admin/serializers.py`
  - `apps/frontoffice/views.py`, `apps/rooms/views.py`
  - `apps/operations/selectors.py`, `apps/operations/serializers/dining.py`, `apps/operations/serializers/facilities.py`
- **Verification**:
  - `manage.py check` (development & testing): `System check identified no issues (0 silenced).`
  - `manage.py migrate` & `makemigrations --check --dry-run`: Applied 3 safe migrations; `No changes detected`.
  - API routes check: Preserved all `233` clean API routes.
  - `pytest -v`: **43 passed, 0 failed, 3 warnings in 6.76s**.
- **Remaining Issues & Risks**:
  - Security/tenancy middleware ordering (`TenantContextMiddleware` before DRF JWT auth), unscoped IDOR lookups, property-level isolation, circular dependencies, and `drf_spectacular` warnings remain for upcoming segments (Segments 04–06).
- **Next Action**: Completed in Segment 04.

---

### Segment 04 — Multi-Tenancy and Property Isolation

- **Date**: 2026-12-09
- **Summary**:
  - Strengthened `TenantContextMiddleware` (`common/tenancy/middleware.py`) to resolve JWT (`Bearer` and `access_token` cookie) users before DRF dispatch, restrict exemptions to public auth/health/schema routes, reject cross-tenant/cross-property `X-Tenant-ID` and `X-Property-ID` spoofing with audited `403` responses, fail closed for SuperAdmins without an active tenant, and audit SuperAdmin cross-tenant access.
  - Added multi-property staff assignment (`User.assigned_properties` in `apps/accounts/models.py` + `accounts.0003_user_assigned_properties`), `_current_property` async-safe `ContextVar` (`common/context.py`, `common/tenancy/context.py`), authoritative access/FK validation (`common/tenancy/access.py`), and `SwitchPropertyView` (`/api/v1/auth/switch-property/`).
  - Updated `TenantScopedQuerySet.for_user` and `TenantScopedModel.save()` to enforce organization and property boundaries plus `property.organization` consistency checks.
  - Eliminated cross-tenant/cross-property IDORs and `.first()`/`.all()` fallbacks across `accounts`, `frontoffice`, `payments`, `reservations` (including `wizard_views.py`), `rooms`, `properties`, `pricing`, `loyalty`, `organizations`, `corporate`, `guests`, and `operations` (`dining`, `services/base.py`, `consumers.py`).
  - Added tenant-aware background task execution (`common/tenancy/tasks.py`), namespaced caching (`common/tenancy/cache.py`), and path-traversal-guarded tenant/property media storage (`common/storage/__init__.py`).
- **Files Created**:
  - `common/tenancy/access.py`
  - `common/tenancy/cache.py`
  - `common/tenancy/tasks.py`
  - `common/storage/__init__.py`
  - `apps/accounts/migrations/0003_user_assigned_properties.py`
  - `tests/test_property_isolation.py`
  - `docs/architecture/MULTI_TENANCY_AND_ISOLATION.md`
- **Files Modified**:
  - `common/context.py`, `common/tenancy/context.py`, `common/tenancy/models.py`, `common/tenancy/middleware.py`
  - `apps/accounts/models.py`, `apps/accounts/admin.py`, `apps/accounts/serializers.py`, `apps/accounts/views.py`, `apps/accounts/urls.py`
  - `apps/frontoffice/views.py`, `apps/payments/views.py`, `apps/reservations/views.py`, `apps/reservations/wizard_views.py`
  - `apps/rooms/views.py`, `apps/properties/views.py`, `apps/pricing/views.py`, `apps/loyalty/views.py`
  - `apps/organizations/views.py`, `apps/corporate/views.py`, `apps/guests/views.py`
  - `apps/operations/consumers.py`, `apps/operations/services/base.py`, `apps/operations/views/dining.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (migration `accounts.0003_user_assigned_properties` already applied).
  - Route compatibility check: `TOTAL_ROUTES: 702`, `API_V1_CLEAN_ROUTES: 347`, `/api/v1/auth/switch-property/` active.
  - `pytest -v`: **51 passed, 0 failed, 3 warnings in 7.06s** (43 existing + 8 new isolation security tests).
- **Remaining Issues & Risks**:
  - Legacy staff users with empty `assigned_properties` retain organization-wide access for backward compatibility until properties are explicitly assigned via Admin/API.
  - Circular model imports and `drf_spectacular` deploy-check warnings remain scheduled for upcoming segments.
- **Next Action**: Completed in Segment 05.

---

### Segment 05 — Authentication and User Management

- **Date**: 2026-12-09
- **Summary**:
  - Enabled SimpleJWT `token_blacklist` (`BLACKLIST_AFTER_ROTATION = True`, `ROTATE_REFRESH_TOKENS = True`), `User.token_version` claim validation, and `revoke_user_tokens()` for deterministic session revocation across logout (`logout_all`), password change, password reset, and user deactivation.
  - Added `CookieTokenRefreshView` (supporting both request body and HttpOnly cookie refresh with cookie rotation), `CSRFTokenView` (`/api/v1/auth/csrf/`), and `enforce_csrf_for_cookie_request` on cookie-authenticated unsafe requests while keeping Bearer auth CSRF-exempt and setting `authentication_classes = []` on `AllowAny` public auth endpoints so stale cookies do not block sign-in or password reset.
  - Updated CORS allowed headers (`x-tenant-id`, `x-property-id`, `x-correlation-id`) and cookie security settings (`CSRF_COOKIE_HTTPONLY = False`, `SESSION_COOKIE_HTTPONLY = True`, `AUTH_COOKIE_SAMESITE`).
  - Strengthened OTP registration and added OTP-based password reset (`/api/v1/auth/password-reset/request/`, `/api/v1/auth/password-reset/confirm/`) reusing HMAC-SHA256 verification with anti-enumeration, purpose isolation (`register` vs `password_reset`), Django password complexity validation (`validate_password`), and masked SMS logging (removing raw OTP codes from logs).
  - Enriched authenticated user context (`apps/accounts/capabilities.py`, login, `/register/`, `/me/`) with `roles`, `permissions`, `enabled_modules`, `organization`, `accessible_properties`, and `active_property`, and hardened `UserViewSet` with explicit `activate`/`deactivate`, self-deactivation prevention, and `SUPER_ADMIN` isolation.
- **Files Created**:
  - `apps/accounts/capabilities.py`
  - `apps/accounts/migrations/0004_user_token_version_alter_registrationotp_purpose.py`
  - `docs/architecture/AUTHENTICATION_AND_USER_MANAGEMENT.md`
- **Files Modified**:
  - `config/settings/base.py`, `config/settings/production.py`
  - `common/tenancy/middleware.py`
  - `apps/accounts/models.py`, `apps/accounts/authentication.py`, `apps/accounts/services.py`, `apps/accounts/serializers.py`, `apps/accounts/views.py`, `apps/accounts/urls.py`
  - `tests/test_accounts.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`accounts.0004` + `token_blacklist` migrations applied cleanly).
  - API route check: `API_V1_CLEAN_ROUTES: 355`, new CSRF & password-reset routes verified active, all existing endpoints preserved.
  - `pytest -v`: **58 passed, 0 failed, 3 warnings in 9.71s** (51 prior tests + 7 new auth/JWT/CSRF/OTP/user-lifecycle tests).
- **Remaining Issues & Risks**:
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
  - SMS delivery defaults to masked logging unless `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER` are configured.
- **Next Action**: Completed in Segment 06.

---

### Segment 06 — Enterprise RBAC and Authorization

- **Date**: 2026-12-09
- **Summary**:
  - Audited existing permission classes and replaced coarse `IsPropertyStaffOrAdmin` guards with resource-, department-, action-, and object-scoped permissions driven by a single default-deny policy engine (`common/permissions/policy.py`).
  - Preserved all 20 platform roles and added backward-compatible property- and department-scoped `UserRoleAssignment` (`apps/accounts/models.py`, migration `accounts.0005_userroleassignment`, `UserRoleAssignmentViewSet` at `/api/v1/auth/role-assignments/`) with privilege-escalation and cross-org FK validation.
  - Enforced strict Shareholder read-only perimeter (and excluded Shareholders from Guest PII endpoints), restricted Guest users strictly to self-service (`/api/v1/reservations/my/` via `IsGuestSelfOnly`), enforced action-level rules (`billing:void_charge`, `payments:refund`, `rooms:transfer`), and implemented `has_object_permission` checks across `ResourcePolicyPermission` subclasses.
  - Unified frontend capability hydration (`apps/accounts/capabilities.py`, `/api/v1/auth/login/`, `/api/v1/auth/me/`, and `GET /api/v1/auth/permissions/`) using `build_resource_matrix`, returning `roles`, `scoped_roles`, `permissions`, `resource_matrix`, `enabled_modules`, `allowed_routes`, and `scopes`.
- **Files Created**:
  - `common/permissions/policy.py`
  - `apps/accounts/migrations/0005_userroleassignment.py`
  - `docs/api/PERMISSION_MATRIX.md`
  - `tests/test_rbac_authorization.py`
- **Files Modified**:
  - `common/permissions/base.py`, `common/permissions/__init__.py`
  - `apps/accounts/models.py`, `apps/accounts/admin.py`, `apps/accounts/capabilities.py`, `apps/accounts/serializers.py`, `apps/accounts/views.py`, `apps/accounts/urls.py`
  - `apps/guests/views.py`, `apps/properties/views.py`, `apps/rooms/views.py`, `apps/reservations/views.py`, `apps/frontoffice/views.py`, `apps/billing/views.py`, `apps/payments/views.py`, `apps/pricing/views.py`, `apps/loyalty/views.py`, `apps/corporate/views.py`, `apps/operations/views/facilities.py`
  - `tests/test_property_isolation.py`, `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`accounts.0005_userroleassignment` applied cleanly).
  - API route check: `API_V1_CLEAN_ROUTES: 362`, existing routes preserved and new `/api/v1/auth/permissions/`, `/api/v1/auth/role-assignments/`, and `/api/v1/reservations/my/` active.
  - `pytest -v`: **64 passed, 0 failed, 3 warnings in 11.73s** (58 prior tests + 6 new RBAC boundary tests covering department isolation, action-level void/refund guards, strict Shareholder read-only & PII exclusion, Guest self-service isolation, object-level permissions, and scoped `UserRoleAssignment`).
- **Remaining Issues & Risks**:
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
  - Department filtering inside multi-department views relies on request-level department policy matching; further row-level department ownership can build cleanly atop `UserRoleAssignment.department` if introduced later.
- **Next Action**: Completed in Segment 07.

---

### Segment 07 — SaaS Platform and Subscription Management

- **Date**: 2026-12-09
- **Summary**:
  - Created configurable database-backed subscription architecture in `apps/organizations/` (`SubscriptionPlan`, `OrganizationSubscription`, `SubscriptionBillingRecord`, migration `organizations.0002`) without hardcoding commercial pricing or arbitrary limits.
  - Built `SubscriptionEntitlementService` and `SubscriptionService` (`apps/organizations/services.py`) enforcing enabled modules (`common/permissions/policy.py`, `apps/accounts/capabilities.py`), property/user/room caps (`PropertyViewSet`, `UserViewSet`, `PlatformUserViewSet`, `RoomViewSet`), downgrade quota validation, and trial/subscription expiry.
  - Enforced suspended, cancelled, and expired organization access blocking (`403 SUBSCRIPTION_INACTIVE` in `common/tenancy/middleware.py`) while carving out safe recovery exceptions for `ORG_ADMIN` subscription/billing routes (`/api/v1/organizations/subscription/`, `/api/v1/organizations/switch-plan/`, `/api/v1/auth/me/`) and full `/api/v1/platform/*` access for `SUPER_ADMIN`.
  - Replaced hardcoded MRR/ARR pricing, synthetic audit logs, and static cache health checks in `apps/platform_admin/` with actual subscription/billing financial calculations (`compute_platform_revenue_metrics`), persisted `PlatformAuditLog` (`platform_admin.0001`, wired via `common/auditing/__init__.py`), live DB & cache probes, `/api/v1/platform/plans/`, and `/api/v1/platform/billing-records/`.
- **Files Created**:
  - `apps/organizations/services.py`
  - `apps/organizations/migrations/0002_subscriptionplan_organizationsubscription_and_more.py`
  - `apps/platform_admin/models.py`, `apps/platform_admin/admin.py`
  - `apps/platform_admin/migrations/0001_initial.py`
  - `docs/architecture/SAAS_PLATFORM_AND_SUBSCRIPTIONS.md`
  - `tests/test_subscriptions_and_platform.py`
- **Files Modified**:
  - `common/auditing/__init__.py`, `common/tenancy/middleware.py`, `common/permissions/policy.py`
  - `apps/accounts/capabilities.py`, `apps/accounts/views.py`, `apps/properties/views.py`, `apps/rooms/views.py`
  - `apps/organizations/models.py`, `apps/organizations/admin.py`, `apps/organizations/serializers.py`, `apps/organizations/views.py`
  - `apps/platform_admin/serializers.py`, `apps/platform_admin/views.py`, `apps/platform_admin/urls.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`organizations.0002` and `platform_admin.0001` applied cleanly).
  - API route check: Preserved existing endpoints alongside new `/api/v1/platform/plans/`, `/api/v1/platform/billing-records/`, and `/api/v1/organizations/subscription/` endpoints (`API_V1_CLEAN_ROUTES: 378`).
  - `pytest -v`: **68 passed, 0 failed, 3 warnings in 13.83s** (64 prior tests + 4 new Segment 07 tests).
- **Remaining Issues & Risks**:
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
  - Platform SuperAdmins configure per-tier commercial pricing and limits via `/api/v1/platform/plans/` or Django Admin; unconfigured plans default honestly to `$0.00` MRR and unrestricted caps.
- **Next Action**: Completed in Segment 08.

---

### Segment 08 — Core Property Management System

- **Date**: 2026-12-09
- **Summary**:
  - Centralized reservation & room status state machines (`common/pms_states.py`) enforcing `Reservation.clean()` transitions and blocking illegal direct room transitions (such as `OCCUPIED -> AVAILABLE` bypassing checkout) in `RoomViewSet.status_transition`.
  - Added database check constraints preventing negative availability, negative locked counts, availability exceeding `total_rooms` (`availability.0002`), and invalid pricing/occupancy bounds (`rooms.0003`).
  - Strengthened `AvailabilityService.lock_inventory` & `release_inventory` with `select_for_update()` plus atomic SQL `F()` conditional updates (`available_rooms__gte=requested_count`) and `check_physical_room_conflict()`, while enforcing strictly read-only `AvailabilitySearchView` validation.
  - Enhanced `ReservationService` & `ReservationViewSet` with concurrency-safe idempotency, physical room double-allocation checks, multi-room group bookings (`room_count` / `quantity`), atomic `modify_reservation` (`PATCH` / `/modify/`), and safe active-reservation delete blocking.
  - Hardened `FrontOfficeService` (`check_in`, `check_out`, `transfer_room`) with `select_for_update()` row locking, same-property/active/occupancy guards, caller instance state synchronization, and automatic turnover `HousekeepingTask` creation on checkout and room transfer; protected guest `id_document_number` with role-aware masking in `GuestProfileSerializer`.
- **Files Created**:
  - `common/pms_states.py`
  - `apps/availability/migrations/0002_roomavailability_avail_nonneg_available_and_more.py`
  - `apps/rooms/migrations/0003_roomrate_room_rate_nonneg_rate_and_more.py`
  - `docs/architecture/CORE_PMS_LIFECYCLE.md`
  - `tests/test_pms_lifecycle_and_concurrency.py`
- **Files Modified**:
  - `apps/availability/models.py`, `apps/availability/services.py`, `apps/availability/views.py`
  - `apps/rooms/models.py`, `apps/rooms/views.py`
  - `apps/reservations/models.py`, `apps/reservations/serializers.py`, `apps/reservations/services.py`, `apps/reservations/views.py`
  - `apps/frontoffice/services.py`, `apps/guests/serializers.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`availability.0002` and `rooms.0003` applied cleanly).
  - API route check: `API_V1_CLEAN_ROUTES: 380` (all prior endpoints preserved + `/reservations/<id>/modify/`).
  - `pytest -v`: **72 passed, 0 failed, 3 warnings in 14.56s** (68 prior tests + 4 new lifecycle, group booking, PII masking, and 4-thread concurrency race tests).
- **Remaining Issues & Risks**:
  - Multi-threaded concurrency verification ran against the test SQLite database using atomic conditional SQL updates + `select_for_update()`; full PostgreSQL `select_for_update()` contention benchmarking should be executed in the PostgreSQL staging/CI environment (`DB_ENGINE=postgresql`).
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
- **Next Action**: Completed in Segment 09.

---

### Segment 09 — Unified Billing and Financial Architecture

- **Date**: 2026-12-09
- **Summary**:
  - Defined explicit Decimal monetary calculation and `ROUND_HALF_UP` currency quantization policy (`common/finance/__init__.py`) covering standard 2-decimal (`USD`, `EUR`, `GBP`, `INR`), zero-decimal (`JPY`, `KRW`, `VND`), and three-decimal (`BHD`, `JOD`, `KWD`, `OMR`, `TND`) currencies.
  - Expanded `ChargeEvent.SOURCE_CHOICES` (`TRANSPORT`, `TAX`, `DISCOUNT`, `ADJUSTMENT`), added self-referencing `reference_event` FK, and added non-negative `Invoice` DB check constraints (`invoice_nonneg_subtotal`, `invoice_nonneg_tax`, `invoice_nonneg_total`) via `billing.0003`.
  - Centralized controlled departmental folio charge routing in `DepartmentBillingService` (`apps/billing/services.py`) and wired `DiningOrderFolioView`, `SpaAppointmentsView` (`postToFolio=True`), and `TransportTripsView` (`postToFolio=True`).
  - Hardened `FolioService`, `ChargeEventService`, and `PaymentService` with `transaction.atomic()`, `select_for_update()` row locking, under-lock idempotency checks, `CLOSED`/`SUSPENDED` folio guards, `record_split_payments`, over-refund prevention in `process_refund`, and persisted `generate_invoice`.
  - Enforced financial immutability (`405 FINANCIAL_IMMUTABLE` on `PUT`/`PATCH`/`DELETE` for Folios and Payments), added role-restricted `POST /api/v1/folios/{id}/adjustments/`, `POST /api/v1/folios/{id}/generate-invoice/`, `POST /api/v1/payments/split/`, DB-aggregated Decimal `night_audit`, and updated `GLExportView` CSV export with `PaymentRefund`, revenue, discount, adjustment, and `2200` tax lines.
- **Files Created**:
  - `common/finance/__init__.py`
  - `apps/billing/migrations/0003_chargeevent_reference_event_alter_chargeevent_source_and_more.py`
  - `docs/architecture/BILLING_AND_FINANCIAL_ARCHITECTURE.md`
  - `tests/test_billing_and_financial_architecture.py`
- **Files Modified**:
  - `apps/billing/models.py`, `apps/billing/services.py`, `apps/billing/serializers.py`, `apps/billing/views.py`
  - `apps/payments/services.py`, `apps/payments/serializers.py`, `apps/payments/views.py`
  - `apps/operations/views/dining.py`, `apps/operations/views/facilities.py`, `apps/operations/views/maintenance_transport.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`billing.0003` applied cleanly).
  - API route check: `TOTAL_ROUTES: 787`, `API_V1_ROUTES: 406` (all prior endpoints preserved + `/adjustments/`, `/generate-invoice/`, `/payments/split/`).
  - `pytest -v`: **78 passed, 0 failed, 3 warnings in 14.86s** (72 prior tests + 6 new billing/payment/currency/GL integration tests).
- **Remaining Issues & Risks**:
  - Under SQLite in-memory shared-cache testing, 4-thread simultaneous write stress can encounter SQLite lock contention across tests whereas production PostgreSQL serializes `select_for_update()` cleanly; PostgreSQL concurrency validation remains recommended prior to production rollout.
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
- **Next Action**: Completed in Segment 10A.

---

### Segment 10A — Restaurant POS and Kitchen Management

- **Date**: 2026-12-09
- **Summary**:
  - Separated dining (`apps/operations/models/dining.py`) and kitchen (`apps/operations/models/kitchen.py`) models while preserving `app_label='operations'`, table identities, and existing migrations, and added nullable `property` scoping FKs plus `billed_charge_event`, `payment_method`, and `billed_at` fields on `DiningOrder` (`operations.0003`).
  - Separated serializers (`serializers/dining.py`, `serializers/kitchen.py`), query selectors (`selectors/dining.py`, `selectors/kitchen.py`, `selectors/operations.py`), services (`services/dining.py`, `services/kitchen.py`), views (`views/dining.py`, `views/kitchen.py`), and domain permissions (`apps/operations/permissions.py`, `'kitchen'` resource policy + `IsKitchenStaff` in `common/permissions/`).
  - Implemented strict `ORDER_STATUS_TRANSITIONS`, `KOT_STATUS_TRANSITIONS`, and `KOT_ITEM_STATUS_TRANSITIONS` state machines, automatic multi-station KOT routing (`KitchenService.create_tickets_for_order`), item -> KOT -> `DiningOrder` preparation rollup, kitchen cancellation order total recalculation, direct restaurant POS settlement (`/api/v1/dining/orders/{pk}/bill/`), and idempotent duplicate-safe room folio posting via `DepartmentBillingService`.
  - Preserved all `/api/v1/dining/` (`18` routes) and `/api/v1/kot/` (`8` routes) endpoints, added `/api/v1/kot/stations/` and `/api/v1/kot/kds/`, and enabled property-authorized `dining_` + `kot_` WebSocket group subscriptions in `HMOSGatewayConsumer`.
- **Files Created**:
  - `apps/operations/models/kitchen.py`
  - `apps/operations/migrations/0003_diningorder_billed_at_and_more.py`
  - `apps/operations/permissions.py`
  - `apps/operations/serializers/kitchen.py`
  - `apps/operations/selectors/__init__.py`, `apps/operations/selectors/dining.py`, `apps/operations/selectors/kitchen.py`, `apps/operations/selectors/operations.py`
  - `apps/operations/services/kitchen.py`
  - `apps/operations/views/kitchen.py`
  - `tests/test_dining_and_kitchen.py`
- **Files Modified**:
  - `apps/operations/models/dining.py`, `apps/operations/models/__init__.py`
  - `apps/operations/serializers/dining.py`, `apps/operations/serializers/__init__.py`
  - `apps/operations/services/base.py`, `apps/operations/services/dining.py`, `apps/operations/services/__init__.py`
  - `apps/operations/views/dining.py`, `apps/operations/views/__init__.py`, `apps/operations/urls.py`, `apps/operations/consumers.py`
  - `common/permissions/policy.py`, `common/permissions/base.py`, `common/permissions/__init__.py`
  - `apps/organizations/services.py`, `apps/accounts/capabilities.py`
  - `docs/PROJECT_PROGRESS.md`
- **Files Removed**:
  - `apps/operations/selectors.py` (replaced cleanly by package `apps/operations/selectors/`)
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`operations.0003` applied cleanly).
  - Route compatibility check: `TOTAL_ROUTES: 792`, `API_V1_ROUTES: 411` (`DINING_ROUTES: 18`, `KOT_ROUTES: 8`), all existing `/api/v1/dining/` and `/api/v1/kot/` endpoints preserved.
  - `pytest` (dining/kitchen/billing/rbac subset): **32 passed, 0 failed in 12.21s**.
  - `pytest -v` (full repository suite): **81 passed, 0 failed, 3 warnings in 16.25s**.
- **Remaining Issues & Risks**:
  - Legacy `DiningTable`, `MenuCategory`, `MenuItem`, and `KitchenStation` models retain `unique_together = [('organization', 'table_number')]` / `[('organization', 'code')]` for existing migration & DB compatibility; if two sibling properties inside one organization later require identical table numbers (e.g. both having `T-01`), transitioning uniqueness to `(organization, property, table_number)` can be scheduled via a dedicated migration.
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
- **Next Action**: Completed in Segment 10B.

---

### Segment 10B — Housekeeping and Maintenance

- **Date**: 2026-12-09
- **Summary**:
  - Added nullable `property` FKs on `HousekeepingTaskType`, `HousekeepingTask`, `LostAndFoundItem`, and `MaintenanceCategory`, plus `blocks_room` and `room_status_before` on `MaintenanceTicket` (`operations.0004`), enabling property-level isolation across housekeeping, lost-and-found, and maintenance workflows.
  - Separated housekeeping and maintenance serializers (`serializers/housekeeping.py`, `serializers/maintenance.py`), selectors (`selectors/housekeeping.py`, `selectors/maintenance.py`), services (`services/housekeeping.py`, `services/maintenance.py`), and views (`views/housekeeping.py`, `views/maintenance.py`).
  - Added centralized room assignability validation (`common/pms_states.py: validate_room_assignable`) integrated across `ReservationService.create_reservation`, `ReservationViewSet.check_in`, `FrontOfficeService.check_in`, `FrontOfficeService.transfer_room`, `RoomViewSet.status_transition`, `RoomViewSet.transfer`, and `HousekeepingService.update_task_status` so maintenance-blocked, out-of-service, or dirty rooms cannot be assigned.
  - Enforced `HOUSEKEEPING_STATUS_TRANSITIONS` and `MAINTENANCE_STATUS_TRANSITIONS`, supervisor/front-desk action-level RBAC (`assign` on housekeeping/maintenance and `claim_lost_found` on lost-and-found), property-scoped staff/technician validation, operational event broadcasts (`housekeeping`, `maintenance`), and post-maintenance `DIRTY` + turnover housekeeping handoff.
- **Files Created**:
  - `apps/operations/migrations/0004_housekeepingtask_property_and_more.py`
  - `apps/operations/serializers/maintenance.py`
  - `apps/operations/selectors/housekeeping.py`, `apps/operations/selectors/maintenance.py`
  - `apps/operations/services/maintenance.py`
  - `apps/operations/views/maintenance.py`
  - `tests/test_housekeeping_and_maintenance.py`
- **Files Modified**:
  - `common/pms_states.py`, `common/permissions/policy.py`
  - `apps/frontoffice/services.py`, `apps/reservations/services.py`, `apps/reservations/views.py`, `apps/rooms/views.py`
  - `apps/operations/models/housekeeping.py`, `apps/operations/models/maintenance.py`
  - `apps/operations/serializers/housekeeping.py`, `apps/operations/serializers/facilities.py`, `apps/operations/serializers/__init__.py`
  - `apps/operations/selectors/operations.py`, `apps/operations/selectors/__init__.py`
  - `apps/operations/services/housekeeping.py`, `apps/operations/services/__init__.py`
  - `apps/operations/views/housekeeping.py`, `apps/operations/views/maintenance_transport.py`, `apps/operations/views/__init__.py`, `apps/operations/urls.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`operations.0004` applied cleanly).
  - Route compatibility check: `TOTAL_ROUTES: 794`, `API_V1_ROUTES: 413` (`HK_ROUTES: 6`, `MAINT_ROUTES: 6`).
  - `pytest -v` (full repository suite): **84 passed, 0 failed, 3 warnings in 17.12s**.
- **Remaining Issues & Risks**:
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
  - Legacy `HousekeepingTaskType` and `MaintenanceCategory` retain organization-scoped `unique_together = [('organization', 'code')]` for existing migration compatibility.
- **Next Action**: Completed in Segment 10C.

---

### Segment 10C — Transport, Security and Cloakroom

- **Date**: 2026-12-09
- **Summary**:
  - Extended `TransportVehicle` and `Driver` with nullable `property`, `vendor_user`, and `vendor_name`, `TransportTrip` with `vendor_name`, `billed_charge_event`, and `billed_at`, `SecurityGateLog` with `visitor_phone`, `id_verified`, `notes`, `logged_by`, and `exited_by`, and `CloakroomTicket` with `received_by`, `released_by`, and `notes` (`operations.0005`).
  - Extracted dedicated serializers with role-based visitor & guest PII masking (`serializers/transport.py`, `serializers/security_cloakroom.py`), query selectors (`selectors/transport.py`, `selectors/security_cloakroom.py`) supporting `DRIVER` & `TRANSPORT_VENDOR` least-privilege scoping, domain services (`services/transport.py`, `services/security_cloakroom.py`), and domain views (`views/transport.py`, `views/security_cloakroom.py`).
  - Implemented `TRIP_STATUS_TRANSITIONS`, property/availability-validated vehicle & driver dispatch (`DispatchTripView`), duplicate-safe guest trip folio billing (`TransportTripFolioView` + `postToFolio`), gate entry/exit double-exit protection, cloakroom deposit/release duplicate-release protection, and `OperationalEventService` broadcasts.
  - Added `'cloakroom'` resource policy (`IsCloakroomStaff`), action-level transport policies (`dispatch`, `manage_fleet`, `bill_folio`), and property-authorized `transport_` + `security_` WebSocket subscriptions.
- **Files Created**:
  - `apps/operations/migrations/0005_cloakroomticket_notes_cloakroomticket_received_by_and_more.py`
  - `apps/operations/serializers/transport.py`, `apps/operations/serializers/security_cloakroom.py`
  - `apps/operations/selectors/transport.py`, `apps/operations/selectors/security_cloakroom.py`
  - `apps/operations/services/transport.py`, `apps/operations/services/security_cloakroom.py`
  - `apps/operations/views/transport.py`, `apps/operations/views/security_cloakroom.py`
  - `tests/test_transport_security_cloakroom.py`
- **Files Modified**:
  - `config/settings/testing.py` (added SQLite `'OPTIONS': {'timeout': 30}` for multi-threaded concurrency test reliability)
  - `common/permissions/policy.py`, `common/permissions/base.py`, `common/permissions/__init__.py`, `apps/operations/permissions.py`
  - `apps/organizations/services.py`, `apps/accounts/capabilities.py`
  - `apps/operations/models/transport.py`, `apps/operations/models/security.py`
  - `apps/operations/serializers/facilities.py`, `apps/operations/serializers/__init__.py`, `apps/operations/selectors/__init__.py`
  - `apps/operations/services/__init__.py`, `apps/operations/views/maintenance_transport.py`, `apps/operations/views/facilities.py`, `apps/operations/views/__init__.py`, `apps/operations/urls.py`, `apps/operations/consumers.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`operations.0005` applied cleanly).
  - Route compatibility check: `TOTAL_ROUTES: 799`, `API_V1_ROUTES: 418` (`TRANSPORT_ROUTES: 9`, `SECURITY_ROUTES: 5`, `CLOAKROOM_ROUTES: 3`).
  - `pytest` (`tests/test_transport_security_cloakroom.py`): **2 passed, 0 failed in 10.71s**.
  - `pytest -v` (full repository suite): **86 passed, 0 failed, 3 warnings in 19.60s**.
- **Remaining Issues & Risks**:
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
  - Legacy `TransportVehicle` retains organization-level `unique_together = [('organization', 'license_plate')]` for migration compatibility.
- **Next Action**: Completed in Segment 10D.

---

### Segment 10D — Inventory and Procurement

- **Date**: 2026-12-09
- **Summary**:
  - Added DB check constraints (`stock_item_nonneg_stock`, `stock_item_nonneg_reorder`) on `StockItem`, `property` + `idempotency_key` + `unique_stock_movement_idempotency` on `StockMovement`, `property` on `StockCategory`, and `supplier_contact` + `received_by` on `PurchaseOrder` (`operations.0006`).
  - Extracted dedicated inventory & procurement serializers (`serializers/inventory.py`), selectors (`selectors/inventory.py`), services (`services/inventory.py`: `InventoryService`, `ProcurementService`), and views (`views/inventory.py`).
  - Hardened `InventoryService.adjust_stock` & `consume_stock` with property-scoped `select_for_update()` locking, atomic SQL `F('current_stock')` conditional decrements preventing negative stock, idempotency_key deduplication, authoritative low-stock/reorder `sync_status()`, and `INVENTORY_LOW_STOCK` / `INVENTORY_STOCK_ADJUSTED` operational events.
  - Implemented `ProcurementService` supporting single/multi-item POs, same-property `StockItem` validation, `PO_STATUS_TRANSITIONS`, and deadlock-safe atomic Goods Receipt (`/api/v1/inventory/po/<pk>/receive/`) blocking double receipts.
  - Added `'consume'` action RBAC in `common/permissions/policy.py`, `inventory_` WebSocket group auth in `consumers.py`, and documented existing vs proposed departmental consumption enhancements in `docs/architecture/INVENTORY_AND_PROCUREMENT.md`.
- **Files Created**:
  - `apps/operations/migrations/0006_purchaseorder_received_by_and_more.py`
  - `apps/operations/serializers/inventory.py`
  - `apps/operations/selectors/inventory.py`
  - `apps/operations/views/inventory.py`
  - `docs/architecture/INVENTORY_AND_PROCUREMENT.md`
  - `tests/test_inventory_and_procurement.py`
- **Files Modified**:
  - `common/permissions/policy.py`
  - `apps/operations/models/inventory.py`, `apps/operations/services/inventory.py`, `apps/operations/services/__init__.py`
  - `apps/operations/serializers/facilities.py`, `apps/operations/serializers/__init__.py`, `apps/operations/selectors/__init__.py`
  - `apps/operations/views/facilities.py`, `apps/operations/views/__init__.py`, `apps/operations/urls.py`, `apps/operations/consumers.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`operations.0006` applied cleanly).
  - Route compatibility check: `TOTAL_ROUTES: 803`, `API_V1_ROUTES: 422` (`INVENTORY_ROUTES: 7`).
  - `pytest -v` (full repository suite): **89 passed, 0 failed, 3 warnings in 20.63s**.
- **Remaining Issues & Risks**:
  - Under SQLite in-memory testing (`DEFERRED` transaction semantics), concurrent multi-thread tests retry transient SQLite `SHARED -> RESERVED` lock upgrades whereas PostgreSQL serializes `select_for_update()` natively.
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
  - Automatic Dining recipe BOM deduction and Housekeeping amenity kit auto-deduction remain documented future enhancements requiring explicit approval.
- **Next Action**: Completed in Segment 10E.

---

### Segment 10E — Spa, Banquets and Event Management

- **Date**: 2026-12-09
- **Summary**:
  - Extended `SpaService` (`is_active`), `SpaAppointment` (`guest` FK, `billed_charge_event`, `billed_at`, `notes`), `BanquetVenue` (`is_active`), and `BanquetEvent` (`billed_charge_event`, `billed_at`, `notes`) via additive migration `operations.0007`.
  - Extracted dedicated serializers with Shareholder PII masking (`serializers/spa_banquets.py`), selectors (`selectors/spa_banquets.py`), domain services (`services/spa_banquets.py`), and views (`views/spa_banquets.py`).
  - Enforced property ownership across services, venues, appointments, events, and folios; implemented therapist slot overlap checks, banquet `startDate < endDate` & capacity checks, row-locked venue booking overlap checks (`/api/v1/events/venues/<pk>/availability/`), strict `SPA_STATUS_TRANSITIONS` & `BANQUET_STATUS_TRANSITIONS`, duplicate-safe folio billing (`SpaAppointmentFolioView`, `EventsFolioView.post`), `spa`/`events` `OperationalEventService` broadcasts, and `spa_`/`events_` WebSocket channel authorization.
  - Preserved all existing endpoints (including BEO `GET /api/v1/events/<pk>/folio/`) and documented supported workflows and feature gaps in `docs/architecture/SPA_AND_EVENTS.md`.
- **Files Created**:
  - `apps/operations/migrations/0007_banquetevent_billed_at_and_more.py`
  - `apps/operations/serializers/spa_banquets.py`
  - `apps/operations/selectors/spa_banquets.py`
  - `apps/operations/services/spa_banquets.py`
  - `apps/operations/views/spa_banquets.py`
  - `docs/architecture/SPA_AND_EVENTS.md`
  - `tests/test_spa_and_events.py`
- **Files Modified**:
  - `apps/operations/models/spa.py`, `apps/operations/models/banquets.py`
  - `apps/operations/serializers/facilities.py`, `apps/operations/serializers/__init__.py`, `apps/operations/selectors/__init__.py`
  - `apps/operations/services/__init__.py`, `apps/operations/views/facilities.py`, `apps/operations/views/__init__.py`, `apps/operations/urls.py`, `apps/operations/consumers.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`operations.0007` applied cleanly).
  - Route compatibility check: `TOTAL_ROUTES: 808`, `API_V1_ROUTES: 427` (`SPA_ROUTES: 5`, `EVENTS_ROUTES: 6`).
  - `pytest` (`tests/test_spa_and_events.py`): **2 passed, 0 failed in 26.05s**.
  - `pytest -v` (full repository suite): **91 passed, 0 failed, 3 warnings in 38.36s**.
- **Remaining Issues & Risks**:
  - Remaining feature gaps documented in `docs/architecture/SPA_AND_EVENTS.md`: dedicated therapist/room roster tables, automated event room-block holds synced to `AvailabilityService`, and custom BEO catalog line-item CRUD.
  - Cross-app circular imports and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
- **Next Action**: Completed in Segment 10F.

---

### Segment 10F — OTA Channels and Human Resources

- **Date**: 2026-12-09
- **Summary**:
  - Extended `OTAChannel` (`status` config states, `provider_code`, `is_enabled`, `configuration_notes`), `ChannelMapping` (`property` FK, `pms_rate_plan_id`, `ota_rate_code`), and `StaffAttendance` (`attendance_date`, `clock_out_time`, `notes`, indexes) via additive migration `operations.0008`.
  - Extracted `serializers/channels_hr.py` (with `EMPLOYEE_PII_ROLES` masking for `name` and `userId`), `selectors/channels_hr.py`, `services/channels.py` (`ChannelConfigurationService`, `ExternalOTAAdapterInterface`, `ExternalIntegrationNotConfiguredError`), `services/hr.py` (`HRService` with org/property employee checks, duplicate active `on_duty` prevention, `ATTENDANCE_STATUS_TRANSITIONS`, and audited `build_attendance_report`), and `views/channels_hr.py` (preserving `/api/v1/channels/` & `/api/v1/hr/staff/` routes and adding `GET /api/v1/hr/reports/` with `hr.report` policy).
  - Replaced the previous fake OTA sync simulation with an explicit external integration boundary raising HTTP `501 Not Implemented` (`EXTERNAL_INTEGRATION_NOT_CONFIGURED`) and recording an `OTA_SYNC_UNCONFIGURED` audit event.
  - Audited all `apps/operations` submodules via AST import analysis: confirmed zero top-level circular imports, documented deferred cross-module runtime edges in `docs/architecture/OPERATIONS_DEPENDENCIES.md`, consolidated duplicate decimal helpers into `apps/operations/services/base.py: parse_decimal`, and removed the obsolete `apps/operations/selectors/operations.py`.
- **Files Created**:
  - `apps/operations/migrations/0008_channelmapping_ota_rate_code_and_more.py`
  - `apps/operations/serializers/channels_hr.py`
  - `apps/operations/selectors/channels_hr.py`
  - `apps/operations/services/channels.py`
  - `apps/operations/services/hr.py`
  - `apps/operations/views/channels_hr.py`
  - `docs/architecture/OPERATIONS_DEPENDENCIES.md`
  - `tests/test_channels_and_hr.py`
- **Files Modified**:
  - `apps/operations/models/channels.py`, `apps/operations/models/hr.py`
  - `apps/operations/serializers/facilities.py`, `apps/operations/serializers/__init__.py`
  - `apps/operations/selectors/__init__.py`
  - `apps/operations/services/base.py`, `apps/operations/services/dining.py`, `apps/operations/services/inventory.py`, `apps/operations/services/spa_banquets.py`, `apps/operations/services/__init__.py`
  - `apps/operations/views/facilities.py`, `apps/operations/views/__init__.py`, `apps/operations/urls.py`
  - `common/permissions/policy.py`
  - `docs/PROJECT_PROGRESS.md`
- **Files Removed**:
  - `apps/operations/selectors/operations.py`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`operations.0008` applied cleanly).
  - Route compatibility check: `TOTAL_ROUTES: 809`, `API_V1_ROUTES: 428` (`CHANNELS_ROUTES: 4`, `HR_ROUTES: 3`).
  - `pytest` (`tests/test_channels_and_hr.py`): **4 passed, 0 failed in 23.68s**.
  - `pytest -v` (full repository suite): **95 passed, 0 failed, 3 warnings in 42.59s**.
- **Remaining Issues & Risks**:
  - No external OTA provider SDK/API adapter (Booking.com, Expedia, etc.) is verified or configured; `POST /api/v1/channels/sync/` intentionally returns `501` until an approved `ExternalOTAAdapterInterface` implementation is built and credentialed.
  - Under SQLite in-memory testing, parallel reservation concurrency tests can occasionally encounter SQLite `database is locked` contention, whereas PostgreSQL serializes `select_for_update()` row locks natively.
  - Cross-app import cleanups outside `apps/operations` and `drf_spectacular` OpenAPI schema warnings remain scheduled for upcoming segments.
- **Next Action**: Completed in Segment 11.

---

### Segment 11 — Real-Time Communication and Event Architecture

- **Date**: 2026-12-09
- **Summary**:
  - Audited and strengthened Daphne/ASGI, Django Channels, Redis, and Celery settings (`config/asgi.py`, `config/settings/base.py`, `production.py`, `testing.py`, `env.py`): added `AllowedHostsOriginValidator` around WebSockets, configured production `RedisCache` + `RedisChannelLayer` with fail-fast `REDIS_URL` validation (`ImproperlyConfigured` if non-Redis), `CELERY_TASK_ACKS_LATE` / `CELERY_TASK_REJECT_ON_WORKER_LOST`, `WS_ALLOW_QUERY_TOKEN` toggle (default `False` in production), and extended `validate_production_environment` to warn on in-memory channel layers, `LocMemCache`, loopback Redis/Celery brokers, or eager Celery execution.
  - Upgraded `OperationalEvent` via additive migration `operations.0009` with `event_version`, `occurred_at`, `idempotency_key` (with conditional unique constraint per organization), `correlation_id`, `delivery_status` (`PENDING`, `BROADCAST`, `DELIVERED`, `FAILED`, `DEAD_LETTER`), `delivery_attempts`, `last_attempt_at`, `broadcast_at`, and `last_error`.
  - Strengthened `OperationalEventService` (`apps/operations/services/events.py`): fixed PostgreSQL aggregate `FOR UPDATE` compatibility by locking `Organization`, enforced idempotency, added recursive secret/PII payload sanitization (`sanitize_event_payload`), isolated property-scoped broadcasts from `notifications_{org_id}` (preventing cross-property leaks), and added post-commit delivery tracking, retry recovery, and client acknowledgement.
  - Added tenant-scoped Celery tasks (`apps/operations/tasks.py`) bound to `tenant_task_context` (`deliver_operational_event_task`, `retry_pending_outbox_events_task`, `emit_executive_kpi_snapshot_task`) and wired sanitized `room_status`, `frontdesk`, and `executive` events in `apps/frontoffice/services.py` and `apps/rooms/views.py`.
  - Hardened `HMOSGatewayConsumer` (`apps/operations/consumers.py`) to prioritize `Authorization` header, HttpOnly cookie, and `Sec-WebSocket-Protocol` (`bearer.<jwt>`), enforce `token_version` revocation and `organization.is_active`, isolate `notifications_property_{id}` & role-gated `executive_{org_id}`, and handle in-band `ack`/`replay`; added RBAC-enforced `GET /api/v1/events/replay/` and `POST /api/v1/events/ack/` while preserving `/api/v1/kot/events/` and existing WebSocket routes (`/ws/`, `/ws/<channel>/`).
  - Documented the full event and WebSocket architecture in `docs/architecture/REALTIME_AND_EVENT_ARCHITECTURE.md` and added `tests/test_realtime_and_events.py`.
- **Files Created**:
  - `apps/operations/migrations/0009_operationalevent_broadcast_at_and_more.py`
  - `apps/operations/tasks.py`
  - `apps/operations/views/events.py`
  - `docs/architecture/REALTIME_AND_EVENT_ARCHITECTURE.md`
  - `tests/test_realtime_and_events.py`
- **Files Modified**:
  - `config/asgi.py`, `config/settings/env.py`, `config/settings/base.py`, `config/settings/production.py`, `config/settings/testing.py`
  - `apps/operations/models/events.py`, `apps/operations/services/events.py`, `apps/operations/consumers.py`
  - `apps/operations/selectors/kitchen.py`, `apps/operations/selectors/__init__.py`
  - `apps/operations/views/kitchen.py`, `apps/operations/views/__init__.py`, `apps/operations/urls.py`
  - `apps/frontoffice/services.py`, `apps/rooms/views.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py check --settings=config.settings.production`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`operations.0009` applied cleanly).
  - Route compatibility check: `TOTAL_ROUTES: 811`, `API_V1_ROUTES: 430`, `WS_ROUTES: 2` (`api/v1/kot/events/`, `api/v1/events/replay/`, `api/v1/events/ack/` verified).
  - `pytest` (`tests/test_realtime_and_events.py`): **6 passed, 0 failed in 15.72s**.
  - `pytest -v` (full repository suite): **101 passed, 0 failed, 3 warnings in 27.77s**.
- **Remaining Issues & Risks**:
  - Live Redis/Celery worker throughput and PostgreSQL `select_for_update()` multi-worker serialization should be smoke-tested against staging Redis + PostgreSQL instances (testing environment executes Celery eagerly with `InMemoryChannelLayer` and SQLite).
  - Legacy `?token=` WebSocket query-param support stays enabled in dev/test (`WS_ALLOW_QUERY_TOKEN=True`) for backward compatibility and defaults to `False` in `production.py`; frontend WebSocket clients should migrate to `access_token` cookies or `Authorization` / `Sec-WebSocket-Protocol` headers.
- **Next Action**: Completed in Segment 12.

---

### Segment 12 — Corporate Governance, Shareholders, Pricing and Loyalty

- **Date**: 2026-12-09
- **Summary**:
  - Restructured `apps/corporate`, `apps/pricing`, and `apps/loyalty` into clean `models.py` / `selectors.py` / `services.py` / `serializers.py` / `views.py` layers while preserving all existing API routes (`/api/v1/corporate/`, `/api/v1/executive/`, `/api/v1/shareholder/`, `/api/v1/pricing/`, `/api/v1/loyalty/`).
  - Applied additive migrations `corporate.0003` (`authorized_properties` M2M & non-negative/percentage check constraints), `pricing.0002` (`priority`, `is_active`, `effective_from`/`effective_to`, `min_rate`/`max_rate`, check constraints), and `loyalty.0002` (optional `property` & `guest` FKs, review response audit fields, campaign dates, `0`-point/stay defaults, check constraints).
  - Implemented unified `CorporateAnalyticsService` & `CorporatePDFService` in `apps/corporate/services.py`: standardized `Occupancy %`, `ADR`, `RevPAR`, and `Net Revenue` formulas; fixed `RevenueMixView` to query actual `ChargeEvent` `status='POSTED'` and real `SOURCE_CHOICES`; removed fabricated `0.42` GOPPAR; enforced `ExecutiveAssignment.assigned_regions` and `ShareholderProfile.authorized_properties` scoping; locked down `ShareholderFinancialDownloadView` (`404` on uncertified/foreign filings) and `ShareholderDividendVoucherView` (`404` on foreign shareholder vouchers); and validated cross-org FKs in governance serializers.
  - Implemented `DynamicPricingService` in `apps/pricing/services.py`: replaced hardcoded `"94% Booked"` occupancy pace with real `Room` occupancy computation, enforced deterministic precedence (`is_manual_override > priority > updated_at > live_occupancy_band`), added `/api/v1/pricing/effective-rates/`, `[min_rate, max_rate]` clamping, conflict detection (`400`), and negative/cross-property guards.
  - Implemented `LoyaltyService` in `apps/loyalty/services.py`: enforced `1..5` rating validation, non-empty review responses (`responded_by`/`responded_at`), `0 < discountPercentage <= 100` & unique active promo codes, member enrollment & review submission endpoints, meaningful empty states, and audit events.
  - Updated `apps/operations/services/events.py` to gate `Organization.select_for_update()` on `connection.features.has_select_for_update` (`False` on SQLite, `True` on PostgreSQL), eliminating SQLite in-memory write-lock contention.
  - Documented formulas, permission scopes, pricing precedence, and dependencies in `docs/architecture/CORPORATE_PRICING_LOYALTY.md` and added `tests/test_corporate_pricing_loyalty.py`.
- **Files Created**:
  - `apps/corporate/migrations/0003_shareholderprofile_authorized_properties_and_more.py`
  - `apps/corporate/selectors.py`, `apps/corporate/services.py`
  - `apps/pricing/migrations/0002_alter_dynamicpricingrule_options_and_more.py`
  - `apps/pricing/selectors.py`, `apps/pricing/services.py`
  - `apps/loyalty/migrations/0002_guestreview_guest_guestreview_property_and_more.py`
  - `apps/loyalty/selectors.py`, `apps/loyalty/serializers.py`, `apps/loyalty/services.py`
  - `docs/architecture/CORPORATE_PRICING_LOYALTY.md`
  - `tests/test_corporate_pricing_loyalty.py`
- **Files Modified**:
  - `apps/corporate/models.py`, `apps/corporate/serializers.py`, `apps/corporate/views.py`
  - `apps/pricing/models.py`, `apps/pricing/serializers.py`, `apps/pricing/views.py`
  - `apps/loyalty/models.py`, `apps/loyalty/views.py`
  - `apps/operations/services/events.py`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected` (`corporate.0003`, `pricing.0002`, `loyalty.0002` applied cleanly).
  - Route compatibility check: `TOTAL_ROUTES: 815`, `API_V1_ROUTES: 434` (`CORPORATE_ROUTES: 24`, `SHAREHOLDER_ROUTES: 16`, `PRICING_ROUTES: 30`, `LOYALTY_ROUTES: 12`).
  - `pytest` (`tests/test_corporate_pricing_loyalty.py`): **4 passed, 0 failed in 17.38s**.
  - `pytest -v` (full repository suite): **105 passed, 0 failed, 3 warnings in 26.75s**.
- **Remaining Issues & Risks**:
  - `CorporateAnalyticsService` reports `gopPar: None` (`expenseLedgerAvailable: False`) because an operating-expense ledger model does not exist in OMNI HMOS.
  - Multi-threaded SQLite in-memory testing remains less strict on row locks than PostgreSQL `SELECT ... FOR UPDATE`; concurrency tests should also be executed against staging PostgreSQL.
- **Next Action**: Completed in Segment 13.

---

### Segment 13 — API Standardization and Frontend Integration

- **Date**: 2026-12-09
- **Summary**:
  - Audited all `/api/v1/` endpoints, serializers, error envelopes (`common/exceptions/handler.py`), pagination (`common/pagination/standard.py`), and `drf-spectacular` schema generation (resolving all `72` unique OpenAPI schema errors down to `0`).
  - Created `common/openapi.py` registering `CookieOrBearerJWTAuthenticationScheme` (`BearerAuth`) and `HMOSAutoSchema` (domain tagging across `/api/v1/`, unique `_by_id` operation IDs for dual-route `APIView`s, `X-Tenant-ID` & `X-Property-ID` header parameters, and clean `OpenApiTypes.OBJECT` fallback for untyped `APIView` endpoints).
  - Added return-type annotations on `SerializerMethodField` getters (`apps/guests/serializers.py`, `apps/organizations/serializers.py`, `apps/platform_admin/serializers.py`, `apps/pricing/serializers.py`) and `@extend_schema` path parameter definitions on `TenantViewSet.retrieve`, `FolioViewSet.void_charge_nested`, and `LoyaltyViewSet.respond_to_review`.
  - Explicitly standardized `DATETIME_FORMAT='iso-8601'`, `DATE_FORMAT='iso-8601'`, and enhanced `SPECTACULAR_SETTINGS` in `config/settings/base.py`, preserving all existing `/api/v1/` routes, `snake_case`/`camelCase` contracts, and pagination/error envelopes.
  - Regenerated `schema.yml` (`264` OpenAPI paths, `0` errors), generated complete endpoint & permission-mapping contracts in `docs/api/API_STANDARDIZATION_AND_FRONTEND_CONTRACTS.md` (with examples explicitly marked as documentation only), and updated `FRONTEND_CONNECTION_GUIDE.md` (CSRF cookie handling, `X-Property-ID`/`X-Correlation-ID`, `/auth/me/` & `/auth/permissions/`, OTP flows, `/loyalty/{id}/respond/`, WebSocket subprotocol/cookie auth & replay/ack, removing legacy sample data references).
  - Added automated schema, Swagger/ReDoc, error-envelope, pagination/filtering/ordering, casing-preservation, and frontend user-context contract tests in `tests/test_api_contracts_and_schema.py`.
- **Files Created**:
  - `common/openapi.py`
  - `docs/api/API_STANDARDIZATION_AND_FRONTEND_CONTRACTS.md`
  - `tests/test_api_contracts_and_schema.py`
- **Files Modified**:
  - `config/settings/base.py`
  - `apps/accounts/views.py`, `apps/billing/views.py`, `apps/loyalty/views.py`
  - `apps/guests/serializers.py`, `apps/organizations/serializers.py`, `apps/platform_admin/serializers.py`, `apps/pricing/serializers.py`
  - `schema.yml`
  - `FRONTEND_CONNECTION_GUIDE.md`
  - `docs/PROJECT_PROGRESS.md`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py makemigrations --check --dry-run`: `No changes detected`.
  - `manage.py spectacular --validate --file schema.yml`: `Errors: 0 (0 unique)`, `Warnings: 3 (3 unique)` (enum-name notices on shared `status`/`role`/`code` choice fields) across `264` OpenAPI paths.
  - `pytest -v` (full repository suite, including Swagger/ReDoc/schema sync and API contracts): **109 passed, 0 failed, 3 warnings in 29.79s**.
- **Remaining Issues & Risks**:
  - `3` minor `ENUM_NAME_OVERRIDES` notices remain on generic field names (`status`, `role`, `code`) across distinct models in `schema.yml`, though OpenAPI validation completes with `0` errors.
  - Dual-convention JSON casing (`snake_case` on core PMS/billing/governance vs `camelCase` on operations/pricing/loyalty) is intentionally preserved for backward compatibility with existing frontend modules.
- **Next Action**: Completed in Segment 14.

---

### Segment 14 — Final Security Audit, Testing and Production Readiness

- **Date**: 2026-12-09
- **Summary**:
  - Conducted final security hardening across API mass-assignment vectors (`PropertySerializer`/`PropertyViewSet.perform_update`, `GuestProfileSerializer`/`GuestProfileViewSet.perform_update`, `RoomViewSet.perform_update`), configured DRF rate limiting (`AnonRateThrottle`, `UserRateThrottle`, `ScopedRateThrottle` for `auth_otp` and `auth_login`), and added strict upload validation (`validate_uploaded_file` in `common/storage/__init__.py`).
  - Strengthened production readiness infrastructure: updated `HealthCheckView` (`/api/v1/health/`) to fail `503` on DB outage, added `ReadinessCheckView` (`/api/v1/ready/`) checking DB, cache, and Channels layer, updated `Dockerfile` default CMD to `daphne -b 0.0.0.0 -p 8000 config.asgi:application`, created `docker-compose.yml` (`db` PostgreSQL 16, `redis` 7, `web`, `celery-worker`, `celery-beat`), and updated `.env.example`.
  - Completed all 12 required Segment 14 documentation deliverables (`TARGET_ARCHITECTURE.md`, `MODULE_DEPENDENCIES.md`, `DATABASE_ERD.md`, `MIGRATION_PLAN.md`, `API_ENDPOINT_INVENTORY.md`, `PERMISSION_MATRIX.md`, `FRONTEND_CONNECTION_GUIDE.md`, `PRODUCTION_DEPLOYMENT.md`, `SECURITY_AUDIT.md`, `TEST_REPORT.md`, `IMPLEMENTATION_REPORT.md`, `PROJECT_PROGRESS.md`).
  - Added `tests/test_final_security_and_readiness.py` (`4` tests) and verified the full suite (`113/113` passing), Django system checks, deploy checks, migration drift, `pip check`, and `schema.yml` validation.
  - Honestly documented remaining staging gates (`Staging-Ready / Conditional Go`): live PostgreSQL concurrency tests failed to run on this Windows host due to missing `psycopg_binary`/`libpq`, and live Redis/Celery integration + `pip-audit` network CVE scanning must run in staging/CI before production cutover.
- **Files Created**:
  - `docker-compose.yml`
  - `docs/api/API_ENDPOINT_INVENTORY.md`
  - `docs/frontend/FRONTEND_CONNECTION_GUIDE.md`
  - `docs/deployment/PRODUCTION_DEPLOYMENT.md`
  - `docs/SECURITY_AUDIT.md`
  - `docs/TEST_REPORT.md`
  - `docs/IMPLEMENTATION_REPORT.md`
  - `tests/test_final_security_and_readiness.py`
- **Files Modified**:
  - `apps/accounts/views.py`, `apps/accounts/urls.py`, `api/v1/urls.py`
  - `apps/properties/serializers.py`, `apps/properties/views.py`
  - `apps/guests/serializers.py`, `apps/guests/views.py`
  - `apps/rooms/views.py`
  - `common/storage/__init__.py`
  - `config/settings/base.py`, `config/settings/testing.py`
  - `Dockerfile`, `.env.example`
  - `docs/architecture/TARGET_ARCHITECTURE.md`, `docs/architecture/MODULE_DEPENDENCIES.md`
  - `docs/database/DATABASE_ERD.md`, `docs/database/MIGRATION_PLAN.md`
  - `docs/api/PERMISSION_MATRIX.md`, `docs/PROJECT_PROGRESS.md`
  - `tests/test_pms_lifecycle_and_concurrency.py`
- **Verification**:
  - `manage.py check`: `System check identified no issues (0 silenced).`
  - `manage.py check --deploy --settings=config.settings.production`: `7` warnings (`3` OpenAPI enum-name notices + `4` expected `hmos.W001`–`W004` dev `.env` warnings).
  - `manage.py makemigrations --check --dry-run`: `No changes detected`.
  - `manage.py spectacular --validate --file schema.yml`: `Errors: 0 (0 unique)`, `Warnings: 3 (3 unique)` (`264` OpenAPI paths).
  - `pip check`: `No broken requirements found.`
  - `pytest -v` (full repository suite): **113 passed, 0 failed, 0 skipped, 3 warnings in 29.98s**.
- **Remaining Issues & Risks**:
  - Live PostgreSQL `SELECT ... FOR UPDATE` concurrency tests and Redis/Celery worker integration tests remain unexecuted locally (Windows host lacks `psycopg_binary`/`libpq`; run via `docker compose` in staging).
  - External `pip-audit`/container CVE scan requires networked CI/staging environment.
  - Production secrets/hosts must replace dev `.env` placeholders prior to production launch.
- **Next Action**: All Segments 01–14 complete. Ready for staging PostgreSQL/Redis verification and user review.

---

### Post-Segment Update — Live Room Availability Search & Default Last-Added Room

- **Date**: 2026-12-13
- **Summary**:
  - Added nullable `Room.created_at` (`apps/rooms/models.py`, migration `apps/rooms/migrations/0004_room_created_at.py`) to track room creation order without breaking existing records.
  - Updated `AvailabilityService.check_availability` (`apps/availability/services.py`) so read-only availability searches fall back to active non-out-of-service room counts when `RoomAvailability` rows have not yet been initialized for future dates (preserving zero DB writes on `GET`).
  - Added `AvailabilityService.get_eligible_rooms_and_default` and updated `AvailabilitySearchView` + `AvailabilitySearchResponseSerializer` (`apps/availability/views.py`, `apps/availability/serializers.py`) to return `available_rooms`, `default_room_id`, and `default_room`—strictly defaulting to the last added room **only if** it is active, `AVAILABLE`, unblocked by maintenance, and conflict-free for the requested dates (otherwise `null`).
  - Added coverage in `tests/test_reservations.py` (`test_availability_search_uninitialized_dates_and_default_last_added_room`) and regenerated `schema.yml`.

---

### Post-Segment Update — Maintenance Ticket `urgent` Priority & Payload Compatibility

- **Date**: 2026-12-14
- **Summary**:
  - Added `('urgent', 'Urgent')` to `MaintenanceTicket.PRIORITY_CHOICES` (`apps/operations/models/maintenance.py`, migration `apps/operations/migrations/0010_alter_maintenanceticket_priority.py`).
  - Added `MaintenanceService._normalize_priority` (`apps/operations/services/maintenance.py`), supporting `'urgent'` and `'normal'` -> `'medium'`, `location` fallback for `area`, `estimatedCost` persistence, and room-blocking for `'urgent'` tickets when a room is linked.
  - Exposed `estimatedCost` in `serialize_maintenance_ticket` (`apps/operations/serializers/maintenance.py`) and added regression test `test_maintenance_urgent_priority_and_frontend_payload_compatibility` in `tests/test_housekeeping_and_maintenance.py`.

---

### Post-Segment Update — Dynamic Cloakroom Sections & Numbered Slots

- **Date**: 2026-12-14
- **Summary**:
  - Added `CloakroomSection` and `CloakroomSlot` models with property-scoped uniqueness constraints and linked nullable `CloakroomTicket.slot` (`apps/operations/models/security.py`, migration `apps/operations/migrations/0011_cloakroomsection_cloakroomslot_cloakroomticket_slot_and_more.py`).
  - Added `serialize_cloakroom_slot` and `serialize_cloakroom_section` with active stored ticket info & PII masking, and added `slotId` to `serialize_cloakroom_ticket` (`apps/operations/serializers/security_cloakroom.py`).
  - Added `get_cloakroom_sections_for_user` (`apps/operations/selectors/security_cloakroom.py`) with prefetched slot/ticket loading.
  - Added `CloakroomSectionService` (`create_section` with bulk slot generation `f"{code}-{n:02d}"`, `delete_section`, `create_slot`, `update_slot_status`, `delete_slot`) and updated `CloakroomService.issue_ticket`/`release_ticket` to atomically lock, occupy, and release linked slots (`apps/operations/services/security_cloakroom.py`).
  - Added `/api/v1/cloakroom/sections/`, `/api/v1/cloakroom/sections/<pk>/`, `/api/v1/cloakroom/slots/`, and `/api/v1/cloakroom/slots/<pk>/` (`apps/operations/views/security_cloakroom.py`, `apps/operations/urls.py`), regenerated `schema.yml`, and added `test_cloakroom_sections_slots_lifecycle_and_isolation` in `tests/test_transport_security_cloakroom.py`.

---

### Post-Segment Update — Transport Trip `POST /api/v1/transport/trips/` 500 Fix

- **Date**: 2026-12-14
- **Summary**:
  - Fixed `AttributeError` (`'str' object has no attribute 'isoformat'`) and `None`/null-field `IntegrityError`/`TypeError` 500s in `TransportService.create_trip` (`apps/operations/services/transport.py`) and `serialize_transport_trip` (`apps/operations/serializers/transport.py`).
  - Added `TransportService._parse_pickup_time` to parse ISO-8601 datetime, date, and `HH:MM` strings into timezone-aware `datetime` values (raising `400 ValidationError` on invalid strings), coerced nullable string/int defaults, aliased `'scheduled'`/`'pending'` status to `'requested'`, and safely handled optional `vehicleId`/`driverId` inputs.
  - Added regression test `test_transport_trip_create_with_iso_pickup_time_and_nullable_fields` in `tests/test_transport_security_cloakroom.py`.

---

### Post-Segment Update — Transport Fleet CRUD, Custom Categories & Direct Trip Assignment

- **Date**: 2026-12-14
- **Summary**:
  - Updated `TransportVehicle.category` to flexible `CharField(max_length=50, default='sedan')` and added `TransportTrip.vehicle_type_requested` (`apps/operations/models/transport.py`, migration `apps/operations/migrations/0012_transporttrip_vehicle_type_requested_and_more.py`).
  - Updated `serialize_transport_trip` (`apps/operations/serializers/transport.py`) to include `vehiclePlate` and `vehicleTypeRequested`.
  - Updated `TransportService` (`apps/operations/services/transport.py`) to normalize custom vehicle categories, support editing `licensePlate` (with org uniqueness check), `category`, `make`, `model`, `name`, `capacity`, `status`, and `vendorName` in `update_vehicle`, added `delete_vehicle` (blocking deletion if assigned to active trips), and updated `create_trip` to support direct `vehicleId` assignment and `vehicleTypeRequested`.
  - Added `DELETE /api/v1/transport/vehicles/<pk>/` on `TransportVehiclesView` (`apps/operations/views/transport.py`), regenerated `schema.yml`, and added `test_transport_custom_vehicle_crud_direct_trip_assignment_and_isolation` in `tests/test_transport_security_cloakroom.py`.

---

### Post-Segment Update — Live Inventory Sync for Newly Added Rooms & Early Check-Out Release

- **Date**: 2026-12-14
- **Summary**:
  - Updated `AvailabilityService.check_availability` and `AvailabilityService.ensure_availability_records` (`apps/availability/services.py`) so read-only availability searches and reservation locking account for newly added or deactivated rooms (`live_total` delta) even when `RoomAvailability` rows already exist from earlier bookings.
  - Updated `FrontOfficeService.check_out` (`apps/frontoffice/services.py`) to release unconsumed future nights (`[max(today, check_in_date) .. check_out_date)`) back to `RoomAvailability` upon early check-out.
  - Added regression test `test_newly_added_room_updates_sold_out_dates_and_early_checkout_releases_inventory` in `tests/test_reservations.py`.

---

### Post-Segment Update — Walk-In `checkInTime`, `checkOutTime`, and `autoCheckIn` Contract
- **Date**: 2026-12-15
- **Summary**:
  - Added `auto_check_in` and `autoCheckIn` boolean fields to `CreateReservationRequestSerializer` (`apps/reservations/serializers.py`) so DRF preserves `autoCheckIn: true` in `validated_data`.
  - Updated `ReservationViewSet.create` (`apps/reservations/views.py`) to refresh `reservation` after `FrontOfficeService.check_in` (and guard against re-checking-in idempotent `IN_HOUSE` replays) so `201 Created` returns `status: "IN_HOUSE"` alongside `check_in_time` and `check_out_time`.
  - Regenerated `schema.yml` and added `test_walk_in_reservation_with_times_and_auto_check_in` in `tests/test_reservations.py`.

---

### Post-Segment Update — Vercel Deployment Automation

- **Date**: 2026-12-26
- **Summary**:
  - Added `vercel.json` routing HTTP requests to `config/wsgi.py` via `@vercel/python` (Python 3.12) and `.vercelignore` excluding local environments, SQLite databases, and secrets.
  - Added `.github/workflows/vercel-deploy.yml` to run `manage.py check` and `pytest` before automated Vercel preview (PR) and production (`main`) deployments.
  - Documented required GitHub Secrets, Vercel environment variables, and WSGI vs. ASGI/Celery runtime boundaries in `docs/deployment/PRODUCTION_DEPLOYMENT.md`.

---

### Post-Segment Update — Removed Daphne Server Dependency

- **Date**: 2026-12-28
- **Summary**:
  - Removed `'daphne'` from `INSTALLED_APPS` in `config/settings/base.py`.
  - Removed `daphne==4.2.3` and its 12 exclusive transitive dependencies (`autobahn`, `Automat`, `cbor2`, `constantly`, `hyperlink`, `Incremental`, `pyOpenSSL`, `service-identity`, `Twisted`, `txaio`, `ujson`, `zope.interface`) from `requirements.txt` (67 → 54 pins; UTF-8 LF preserved).
  - Updated `Dockerfile` and `docker-compose.yml` to run the existing `gunicorn` WSGI server (`gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3`).
  - Retained `channels`, `channels-redis`, and `config/asgi.py` so existing ASGI routing and WebSocket tests stay intact.
  - Updated `docs/deployment/PRODUCTION_DEPLOYMENT.md` and `FRONTEND_CONNECTION_GUIDE.md`.

---

### Post-Segment Update — Supabase PostgreSQL Configuration Support

- **Date**: 2026-12-28
- **Summary**:
  - Updated `config/settings/base.py` to support optional `DATABASE_URL` parsing (stdlib `urllib.parse`), `DB_SSLMODE` (auto-defaulting to `require` for `.supabase.co`/`.supabase.com` hosts), and `DB_DISABLE_SERVER_SIDE_CURSORS` while preserving `DB_*` variables and SQLite fallback.
  - Added `psycopg-binary==3.3.5` to `requirements.txt` and installed it in local `env/` (fixing `ImportError: no pq wrapper available` on Windows and ensuring Vercel serverless compatibility).
  - Updated local `.env` to target Supabase PostgreSQL (`db.rwxsxybhmzzzltcexute.supabase.co:5432/postgres`, `DB_SSLMODE=require`, password left as `[YOUR-DATABASE-PASSWORD]` placeholder) and updated `.env.example`.
  - Guarded `config/settings/testing.py` with `TEST_USE_POSTGRES=1` so `pytest` stays isolated on `test_db.sqlite3` instead of hitting a remote `.env` database.

---

### Post-Segment Update — Fix Missing `requirements.txt` in Vercel Build

- **Date**: 2026-12-28
- **Summary**:
  - Fixed `ModuleNotFoundError: No module named 'django'` on Vercel runtime by adding `!requirements.txt` after `*.txt` in `.vercelignore`, which had been excluding `requirements.txt` from the Vercel build upload.

---

### Post-Segment Update — Bump Vercel & CI Python Version to 3.14

- **Date**: 2026-12-28
- **Summary**:
  - Added `.python-version` (`3.14`) and removed the hardcoded `"runtime": "python3.12"` from `vercel.json` so Vercel's `uv lock` resolves `django-unfold==0.111.0` (`>=3.13,<4.0`) and matches the local Python `3.14.3` environment.
  - Updated `.github/workflows/vercel-deploy.yml` from Python `3.12` to `3.14`.

---

### Post-Segment Update — Production IPv6/Serverless Database & Security Hardening

- **Date**: 2026-12-28
- **Summary**:
  - Diagnosed Vercel production `OperationalError at /admin/login/` (IPv6-only Supabase direct host `db.<ref>.supabase.co` unreachable from IPv4-only Vercel runtime) and exposed Django traceback page (`config/wsgi.py` defaulting to `config.settings.development` with `DEBUG=True`).
  - Extracted `build_database_config()` into `config/settings/env.py` with `DATABASE_URL` precedence, URL-decoded credentials, `CONN_MAX_AGE=0` on Vercel/port `6543`, `connect_timeout=10`, auto SSL for Supabase, and transaction pooler (`port 6543`) support (`DISABLE_SERVER_SIDE_CURSORS=True`, `prepare_threshold=None`).
  - Hardened `config/settings/production.py` (`DEBUG=False`, fail-fast PostgreSQL enforcement, no silent SQLite fallback, mandatory SSL, placeholder password check, `ALLOWED_HOSTS`-derived `CSRF_TRUSTED_ORIGINS`, extended deploy checks for direct Supabase IPv6 hosts).
  - Updated `config/wsgi.py` to default `DJANGO_SETTINGS_MODULE` to `config.settings.production` and export `app = application`.
  - Added credential URL redaction in `common/logging.py` (`StructuredJsonFormatter`).
  - Updated `.env.example` with Supabase IPv4-compatible Session Pooler format and production variables (no secrets committed).

---

### Post-Segment Update — Fix Production Static CSS (WhiteNoise + Django 6.1 `STORAGES`)

- **Date**: 2026-12-28
- **Summary**:
  - Migrated deprecated `STATICFILES_STORAGE` to Django 6.1 `STORAGES` across `config/settings/base.py`, `production.py`, and `testing.py`.
  - Enabled `whitenoise.middleware.WhiteNoiseMiddleware` unconditionally in `config/settings/production.py` (previously skipped whenever `DJANGO_DEBUG=True` was present in `.env`/Vercel env before `production.py` forced `DEBUG=False`).
  - Set `WHITENOISE_USE_FINDERS = True` with `CompressedStaticFilesStorage` so Django Admin, Unfold, DRF, and Swagger UI CSS/JS serve cleanly on Vercel even when `staticfiles/` is gitignored.

---

### Post-Segment Update — Dedicated Platform SuperAdmin Auth Routes

- **Date**: 2026-12-30
- **Summary**:
  - Diagnosed `POST /api/v1/auth/login/` returning `400 Bad Request` for root SuperAdmins (`admin@gmail.com`, `organization=None`) because hotel tenant login intentionally fails closed without an active organization.
  - Added dedicated `/api/v1/platform/auth/login/`, `/api/v1/platform/auth/me/`, `/api/v1/platform/auth/refresh/`, and `/api/v1/platform/auth/logout/` endpoints in `apps/platform_admin/` strictly restricted to `is_superuser=True`, supporting `organization=None` without relaxing hotel tenant isolation.
  - Exempted `/api/v1/platform/auth/{login,refresh,logout}/` in `common/tenancy/middleware.py`.
  - Added 3 regression tests in `tests/test_platform_admin.py`.
