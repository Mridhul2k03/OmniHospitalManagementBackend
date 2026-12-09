# OMNI HMOS — Restructuring & Migration Plan

This document outlines the phased, zero-downtime restructuring plan for OMNI HMOS, separating **completed safe structural changes** (Segment 02) from **risky physical/behavioral changes** requiring explicit segment approval.

---

## 1. Completed Safe Structural Changes (Segment 02)

All changes below preserve existing Django `app_label`s, migration dependencies, table names, model identities, and HTTP/WebSocket routes:

1. **Centralized API Gateway (`api/v1/urls.py`)**: Extracted `/api/v1/*` URL wiring out of `config/urls.py` into `api/v1/urls.py`.
2. **Internal `apps/operations` Domain Separation**:
   - Split `operations/models.py` (1,018 lines) -> `operations/models/{dining,housekeeping,maintenance,transport,inventory,spa,security,banquets,channels,hr,events}.py` with package `__init__.py` re-exports (`makemigrations operations --check` confirmed zero drift).
   - Split `operations/views.py` (1,203 lines) -> `operations/views/{helpers,dining,housekeeping,maintenance_transport,facilities}.py`.
   - Split `operations/serializers.py` -> `operations/serializers/{dining,housekeeping,facilities}.py`.
   - Split `operations/services.py` -> `operations/services/{base,events,dining,housekeeping,inventory}.py`.
   - Added `operations/selectors.py` and `operations/events.py`.
3. **Serializer & Selector Extraction Across Domain Apps**:
   - Extracted `serializers.py` from `views.py` in `organizations`, `properties`, `rooms`, `guests`, `frontoffice`, `reservations`, `billing`, `payments`, and `corporate`.
   - Extracted `apps/reservations/selectors.py` for arrival/departure/in-house queries.
4. **Shared `common/` Layer Consolidation**:
   - Added `common/middleware/`, `common/constants/`, `common/validators/` (reused by `accounts.services` and `operations.views`), and `common/events/`.

---

## 2. Proposed Physical Restructuring Plan (Requires Approval / Later Segments)

> **Why Not Move Models Physically Across Django Apps Yet?**  
> Changing a model's `app_label` (e.g., moving `KOTTicket` from `operations` to `kitchen`) alters `django_content_type`, migration dependency graphs, foreign-key references across apps, and database table names unless orchestrated carefully with `Meta.db_table` + `SeparateDatabaseAndState` migrations. Per project rules, risky physical model moves are proposed below and deferred until security and schema stabilization are complete.

### Phase A — Database Integrity & Migration Alignment (Proposed Segment 03)
- Generate and review migration `0002` in `apps/reservations` for the pending `unique_reservation_per_property_idempotency` constraint.
- Add `Payment` `(property, idempotency_key)` uniqueness constraint and `select_for_update()` guard.
- Fix broken model/query usages (`RevenueMixView` `POSTED`/`ROOM_RATE` filters, `RoomViewSet.perform_create` `base_price` typo).

### Phase B — Tenancy, JWT & Property-Level Security Hardening (Proposed Segment 04)
- Move `CookieOrBearerJWTAuthentication` to `common/authentication/` (keeping re-export in `apps/accounts/authentication.py`).
- Resolve tenant context after JWT authentication (via DRF authenticator/permission integration + middleware support for `omni_tenant_id` cookie) so `get_current_tenant()` is populated on all JWT API requests.
- Eliminate all unscoped `.objects.get()` / `.first()` / `.all()` lookups across `frontoffice`, `payments`, `reservations`, `rooms`, `pricing`, `loyalty`, and `CheckInWizardView`.
- Introduce property-level assignment (`UserPropertyAssignment` / M2M) and `IsPropertyAuthorized` permission enforcement.
- Decouple `common/tenancy/middleware.py` from direct `apps.organizations.models` imports via `django.apps.apps.get_model(settings.TENANT_MODEL)` or resolver hook.

### Phase C — Break Inter-App Circular Dependencies (Proposed Segment 05)
1. **`accounts <-> organizations`**: Extract organization+admin provisioning into a dedicated onboarding service (`apps/organizations/services.py` or `apps/platform_admin/services.py`) so `OrganizationViewSet.create` no longer duplicates or imports `User` directly inside `views.py`.
2. **`billing <-> payments`**: Decouple `Folio.recalculate_balance()` from importing `apps.payments.models.PaymentRefund` directly (pass net payment totals via a ledger settlement service in `apps/billing/services.py` / `apps/payments/services.py`, or query via reverse relation `self.payments` + `refunds`).
3. **`frontoffice <-> reservations` & `frontoffice <-> rooms`**: Route check-in, check-out, and room-transfer orchestration exclusively through `FrontOfficeService` without `reservations` or `rooms` ViewSets importing `FrontOfficeService` cyclically (or consolidate check-in/stay orchestration into a higher-level stay facade).

### Phase D — Optional Physical Extraction of `operations` Sub-Domains (Future Phase, Only If Required)
If independent Django apps (`dining`, `kitchen`, `housekeeping`, `maintenance`, `transport`, `spa`, `security`, `cloakroom`, `inventory`, `procurement`, `banquets`, `channels`, `human_resources`) are still desired after Phase C:
1. Keep explicit `db_table = 'operations_<table_name>'` in `Meta` on every moved model so zero table renames or data copies occur.
2. Execute `SeparateDatabaseAndState` migrations (`DeleteModel` in `operations` state-only + `CreateModel` in target app state-only) in a dedicated maintenance window with `django_content_type` migration update.
3. Update `INSTALLED_APPS` and `api/v1/urls.py` atomically while preserving every `/api/v1/<module>/` route.
*(Note: Because `apps/operations/` now has clean internal sub-domain boundaries in `models/`, `serializers/`, `services/`, and `views/`, physical extraction is optional and low-urgency.)*

### Phase E — Performance, OpenAPI Hygiene, Celery & Audit Logging (Proposed Segment 06)
- Eliminate N+1 queries in `corporate`, `organizations`, `platform_admin`, `billing`, and `operations` using `selectors.py` + `select_related`/`prefetch_related`/`annotate`.
- Add `common/auditing/` persistent `AuditLog` model replacing synthesized `PlatformAuditLogViewSet`.
- Add `tasks.py` for Celery async email/SMS OTP, night audit, and outbox fan-out.
- Resolve all 201 `drf_spectacular` warnings (`OpenApiAuthenticationExtension`, `@extend_schema`, deduplicated routes) and regenerate `schema.yml`.
