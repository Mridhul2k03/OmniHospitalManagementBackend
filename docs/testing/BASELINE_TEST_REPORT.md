# OMNI HMOS — Baseline Test & Verification Report

**Audit Date**: 2026-12-09  
**Python Executable**: `.\env\Scripts\python.exe` (Python 3.14.3)  
**Test Settings**: `config.settings.development` (SQLite, `InMemoryChannelLayer`)

---

## 1. Automated Test Suite Results (`pytest -v`)

Command executed: `.\env\Scripts\python.exe -m pytest -v`  
Outcome: **43 passed, 0 failed, 3 warnings in 53.25s**

| Test File | Test Class | Cases | Status |
| :--- | :--- | :---: | :--- |
| `tests/test_accounts.py` | `TestAccountsAndAuth` | 8 | PASSED (8/8) |
| `tests/test_hmos_specification_endpoints.py` | `TestHMOSSpecificationEndpoints` | 12 | PASSED (12/12) |
| `tests/test_operations_persistence.py` | `TestPersistentOperationsAndPartialRefund` | 5 | PASSED (5/5) |
| `tests/test_platform_admin.py` | `TestPlatformSuperAdmin` | 6 | PASSED (6/6) |
| `tests/test_pms_frontoffice.py` | `TestPMSAndFrontOffice` | 5 | PASSED (5/5) |
| `tests/test_reservations.py` | `TestReservationAndAvailabilityEngine` | 4 | PASSED (4/4) |
| `tests/test_tenancy.py` | `TestMultiTenancyAndAccessControl` | 3 | PASSED (3/3) |
| **Total** | | **43** | **43 PASSED** |

### Warnings Observed During Test Run
1. `RemovedInDjango70Warning` (`pytest_django/plugin.py:394`): `EMAIL_BACKEND` setting deprecation notice for Django 7.0.
2. `DeprecationWarning` (`daphne/__init__.py:14`, emitted twice): `asyncio.WindowsSelectorEventLoopPolicy` deprecation notice for Python 3.16.

---

## 2. Django System Checks

### 2.1 Development System Check
Command: `.\env\Scripts\python.exe manage.py check`  
Result: `System check identified no issues (0 silenced).` (Exit code `0`)

### 2.2 Production Deploy System Check
Command: `.\env\Scripts\python.exe manage.py check --deploy --settings=config.settings.production`  
Result: `System check identified 201 issues (0 silenced).` (Exit code `0` — all warnings/errors reported by `drf_spectacular`)

Breakdown of the 201 `drf_spectacular` messages:
- **`drf_spectacular.W001`**: Repeated `CookieOrBearerJWTAuthentication` missing `OpenApiAuthenticationExtension`, `SerializerMethodField` missing type hints (`FolioSerializer.get_room_number`, `OrganizationSerializer`, `PlatformTenantSerializer`, `DynamicPricingRuleSerializer`), duplicate `Payment` component identity (`apps.payments.views.PaymentSerializer` vs `apps.billing.views.PaymentSerializer`), `role` enum collision, and `operationId` collisions from duplicate URL registrations (`/api/v1/tenants/`, `/api/v1/channels/`, `/api/v1/dining/menu/`, `/api/v1/dining/menu-items/`, `/api/v1/dining/tables/`, `/api/v1/dining/kot/`, `/api/v1/kot/orders/`, `/api/v1/housekeeping/tasks/`, `/api/v1/hr/staff/`, `/api/v1/inventory/stock/`, `/api/v1/maintenance/tickets/`, `/api/v1/maintenance/work-orders/`, `/api/v1/reservations/digital-check-in/`, `/api/v1/spa/appointments/`, `/api/v1/transport/trips/`).
- **`drf_spectacular.W002`**: `unable to guess serializer` on `APIView` classes without `serializer_class` or `@extend_schema` across `accounts`, `billing`, `corporate`, `loyalty`, `operations`, and `platform_admin`.

---

## 3. Migration Validation

- `.\env\Scripts\python.exe manage.py showmigrations`: All existing migrations across 18 apps are applied (`[X]`).
- `.\env\Scripts\python.exe manage.py makemigrations --check --dry-run`: **Exited with code 1** — detected 1 unmigrated model change:
  - `apps/reservations`: `+ Create constraint unique_reservation_per_property_idempotency on model reservation`

---

## 4. Notable Test Coverage Gaps Identified

1. **No real JWT header / cookie middleware tests**: All API tests use `client.force_authenticate(...)`, which bypasses `CookieOrBearerJWTAuthentication` and hides the fact that `TenantContextMiddleware` runs before DRF JWT auth on live HTTP requests.
2. **No property-level isolation tests**: Only organization-level isolation is tested (`test_tenancy.py`); multi-property isolation within the same organization is untested and unimplemented.
3. **No tests for cross-tenant IDOR on object-ID payloads**: Passing another tenant's `property_id`, `room_id`, `reservation_id`, or `folio_id` to `FrontOfficeViewSet`, `PaymentViewSet`, `RoomViewSet.transfer`, `ReservationViewSet.create`, or `DynamicPricingViewSet` is untested.
4. **Untested endpoints & consumers**: `RevenueMixView`, `CorporateKPIView`, `OccupancyTrendView` data assertions, `ShareholderProfileView`, `ShareholderDividendViewSet`, `ShareholderReportViewSet`, `CheckInWizardView`, `FolioViewSet.void_charge`, `Property`/`Building`/`Floor`/`Room`/`GuestProfile` CRUD, and `HMOSGatewayConsumer` WebSockets.
5. **No PostgreSQL CI/test run**: Baseline runs on SQLite (`db.sqlite3` / in-memory test DB); `select_for_update()` locking semantics and PostgreSQL conditional unique constraints are not exercised against PostgreSQL in tests.
