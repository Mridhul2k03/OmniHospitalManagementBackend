# OMNI HMOS — Core Infrastructure Documentation

**Segment**: Segment 03 — Core Infrastructure and Database Architecture

---

## 1. Settings & Environment Management (`config/settings/`)

Settings are modularized across four environment-specific modules backed by centralized helpers in `config/settings/env.py`:

| File | Purpose | Key Behavior |
| :--- | :--- | :--- |
| `config/settings/env.py` | Environment parsing & validation | `get_env_str`, `get_env_bool`, `get_env_int` (with bounds), `get_env_list`, and `validate_production_environment`. |
| `config/settings/base.py` | Shared core settings | Django apps, middleware, PostgreSQL/SQLite switch, DRF, SimpleJWT, Channels, Celery, Redis, Unfold admin, OTP TTL/cooldown settings, and structured `LOGGING`. |
| `config/settings/development.py` | Local development | `DEBUG=True`, `ALLOWED_HOSTS=['*']`, `CORS_ALLOW_ALL_ORIGINS=True`, `InMemoryChannelLayer`. |
| `config/settings/testing.py` | Automated test runs (`pytest.ini`) | `DEBUG=False`, `InMemoryChannelLayer`, `locmem.EmailBackend`, `MD5PasswordHasher` for fast test fixtures, isolated `test_db.sqlite3` (or PostgreSQL if `DB_ENGINE` sets `postgresql`). |
| `config/settings/production.py` | Production hardening | SSL redirect, HSTS (`31536000s`), secure cookies, `RedisChannelLayer`, plus `@register(Tags.security, deploy=True)` check `check_production_environment` flagging dev secret keys, SQLite in prod, or wildcard `ALLOWED_HOSTS`. |

---

## 2. Base Models & Multi-Tenant Managers (`common/tenancy/models.py`)

- **`UUIDModel`**: Abstract base with `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`.
- **`TimeStampedModel`**: Abstract base providing indexed `created_at` and `updated_at`.
- **`SoftDeletableModel` / `SoftDeletableManager`**: Defaults `objects` to `is_active=True`, preserves `all_objects` for recovery/audits, and safely updates `is_active` (plus `updated_at` when present) on `.soft_delete()` / `.restore()`.
- **`TenantScopedModel` / `TenantScopedManager` / `TenantScopedQuerySet`**:
  - Binds `organization` FK (`on_delete=models.CASCADE`, indexed).
  - Auto-populates `organization` from thread/async-safe `ContextVar` (`common.context.get_current_tenant()`).
  - `for_user(user)` enforces active-user checks, grants `.all()` to `SUPER_ADMIN` / `is_superuser`, and filters to `user.organization` for tenant users.

---

## 3. Request Context, Structured Logging & Auditing

- **Correlation IDs (`common/exceptions/middleware.py`, `common/context.py`)**:
  - `CorrelationIdMiddleware` reads `X-Request-ID` / `X-Correlation-ID` (or generates a UUID4), attaches it to `request.correlation_id`, binds it to `_current_request_id` `ContextVar`, returns both headers on the response, and clears the `ContextVar` in a `finally` block.
- **Structured Logging (`common/logging.py`)**:
  - `RequestContextFilter` injects `request_id`, `tenant_id`, and `tenant_code` into all log records.
  - `StructuredJsonFormatter` emits single-line JSON logs when `DEBUG=False`; development uses readable structured console formatting.
- **Audit Infrastructure (`common/auditing/__init__.py`)**:
  - `emit_audit_event(...)` emits structured JSON events to the `hmos.audit` logger enriched with `timestamp`, `request_id`, `organization_id`, `actor_id`, `actor_email`, `action`, `resource_type`, `resource_id`, and `metadata`.
  - Wired into critical financial mutations (`PaymentService.record_payment`, `PaymentService.process_refund`, `ChargeEventService.void_charge_event`).

---

## 4. Exception Handling, Pagination & Validators

- **Exception Envelope (`common/exceptions/handler.py`)**:
  - Translates `django.core.exceptions.ValidationError` -> HTTP `400 VALIDATION_ERROR` and `ObjectDoesNotExist` -> HTTP `404 NOT_FOUND` before delegating to DRF's `exception_handler`, preventing unhandled 500s on model `.clean()` or lookup failures.
  - Maps HTTP `429` (`Throttled`) to `RATE_LIMITED` and handles list-based validation errors cleanly.
- **Pagination (`common/pagination/standard.py`)**:
  - `StandardResultsSetPagination` (`page_size=20`, `max_page_size=100`) returns `{ success, data, results, meta: { count, total_pages, current_page, page_size, next, previous, request_id } }`.
- **Shared Validators (`common/validators/__init__.py`)**:
  - Provides `is_valid_uuid`, `validate_phone_format`, `validate_positive_decimal`, `validate_non_negative_decimal`, and `validate_date_range`.

---

## 5. Query Optimization Summary (Segment 03)

- Eliminated `N+1` organization count queries in `OrganizationViewSet` and `PlatformTenantViewSet` via `Count('users', distinct=True)` and `Count('properties_property_set', distinct=True)` annotations.
- Added `select_related` / `prefetch_related` across `ReservationViewSet`, `StayLogViewSet`, `FolioViewSet`, `ChargeEventViewSet`, `PaymentViewSet`, `RoomTypeViewSet`, `RoomViewSet`, `get_dining_tables_for_user` (`Prefetch` active orders), and `serialize_purchase_order` (reusing prefetched `items`).
