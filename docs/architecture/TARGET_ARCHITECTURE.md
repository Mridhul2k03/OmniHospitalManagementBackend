# OMNI HMOS — Target Modular Monolith Architecture

**Segment**: Segment 02 – Segment 14 (Final Realized Modular Monolith)  
**Status**: Completed across Segments 02–14 while preserving all Django `app_label`s, migration histories, table names, and `/api/v1/` API routes.

---

## 1. Architectural Principles

1. **Domain-Oriented Modular Monolith**: Clear bounded contexts organized by hospitality domain rather than monolithic `views.py` / `models.py` files or premature microservices.
2. **Strict Layering Within Each Domain**:
   - `models/` — Persistence schema, DB constraints, and entity invariants.
   - `selectors/` (`selectors.py`) — Reusable, read-only, tenant-scoped ORM query builders.
   - `services/` (`services.py`) — Transactional business workflows and state transitions.
   - `serializers/` (`serializers.py`) — Request validation and response representation.
   - `views/` (`views.py`) — Thin HTTP orchestration, status codes, and schema metadata.
   - `permissions.py` — Domain-specific authorization policies.
   - `events.py` — Domain event emission & WebSocket/async integration contracts.
   - `tasks.py` — Asynchronous Celery background jobs (introduced where needed).
3. **Zero Breaking Changes**: Existing `INSTALLED_APPS` labels, `db_table` names, migration chains, and `/api/v1/*` routes remain intact.

---

## 2. Target Logical Structure vs. Physical Realization

| Logical Target Module | Current Physical Realization (Preserved `app_label`) | Notes |
| :--- | :--- | :--- |
| `config/settings/` | `config/settings/{env,base,development,testing,production}.py` | Centralized env validation, WSGI/ASGI/Celery/Unfold/OpenAPI config |
| `api/v1/` | `api/v1/urls.py` | Centralized API v1 gateway imported by `config/urls.py` |
| `common/tenancy/` | `common/tenancy/{models,middleware,context,access,cache,tasks}.py` | `TenantScopedModel`, `TenantScopedManager`, `ContextVar` middleware, access/cache/task isolation |
| `common/middleware/` | `common/middleware/__init__.py` | Unified middleware exports (`CorrelationIdMiddleware`, `TenantMiddleware`) |
| `common/permissions/` | `common/permissions/{base,policy}.py` | Centralized default-deny RBAC policy engine across 20 roles & 6 scopes |
| `common/exceptions/` | `common/exceptions/{handler,middleware}.py` | Standard error envelope (`VALIDATION_ERROR`, etc.) & correlation ID |
| `common/pagination/` | `common/pagination/standard.py` | `StandardResultsSetPagination` (`success`, `data`, `results`, `meta`) |
| `common/validators/` | `common/validators/__init__.py` | Shared UUID & phone validators |
| `common/constants/` | `common/constants/__init__.py` | Shared stay/room/subscription constants |
| `common/events/` | `common/events/__init__.py` | `DomainEvent` contract |
| `common/authentication/` | `apps/accounts/authentication.py` | Dual Cookie + Bearer JWT auth + `token_version` & CSRF |
| `common/auditing/`, `common/storage/`, `common/finance/`, `common/openapi.py`, `common/pms_states.py` | Implemented in `common/` | DB `PlatformAuditLog` + structured audit logger, upload/path validation, `Decimal` rounding, `HMOSAutoSchema`, PMS state machines |
| `apps/accounts/` | `apps/accounts/` | Custom `User`, `RegistrationOTP`, OTP services, auth views |
| `apps/organizations/` & `apps/subscriptions/` | `apps/organizations/` | `Organization` entity & subscription tier lifecycle |
| `apps/platform_admin/` | `apps/platform_admin/` | SaaS SuperAdmin control center |
| `apps/properties/` & `apps/departments/` | `apps/properties/` | `Property`, `Building`, `Floor`, policies (`serializers.py` extracted) |
| `apps/rooms/`, `apps/availability/`, `apps/guests/` | Same physical apps | `serializers.py` extracted in `rooms` & `guests` |
| `apps/reservations/`, `apps/frontoffice/` | Same physical apps | `serializers.py` & `selectors.py` extracted |
| `apps/billing/`, `apps/payments/`, `apps/finance/` | `apps/billing/` + `apps/payments/` | `serializers.py` extracted; `finance` GL export currently served by `billing.GLExportView` |
| `apps/dining/`, `apps/kitchen/` | `apps/operations/{models,serializers,selectors,services,views}/{dining,kitchen}.py` | Dedicated domain modules inside `operations` |
| `apps/housekeeping/` | `apps/operations/{models,serializers,selectors,services,views}/housekeeping.py` | Dedicated domain modules inside `operations` |
| `apps/maintenance/`, `apps/transport/` | `apps/operations/{models,serializers,selectors,services,views}/{maintenance,transport}.py` | Dedicated domain modules inside `operations` |
| `apps/inventory/`, `apps/procurement/` | `apps/operations/{models,serializers,selectors,services,views}/inventory.py` | Dedicated domain modules inside `operations` |
| `apps/spa/`, `apps/security/`, `apps/cloakroom/`, `apps/banquets/`, `apps/channels/`, `apps/human_resources/` | `apps/operations/{models,serializers,selectors,services,views}/{security_cloakroom,spa_banquets,channels_hr}.py` & `services/{channels,hr}.py` | Dedicated domain modules inside `operations` |
| `apps/notifications/` & `apps/integrations/` | `apps/operations/services/events.py`, `tasks.py`, `consumers.py`, `routing.py`, `views/events.py`, `services/channels.py` | Transactional outbox + Celery retry + WS gateway + external OTA adapter boundary |
| `apps/pricing/`, `apps/loyalty/` | `apps/pricing/`, `apps/loyalty/` (`selectors.py`, `services.py`, `serializers.py`, `views.py`) | Real-occupancy dynamic pricing & validated loyalty CRM |
| `apps/corporate/`, `apps/shareholders/`, `apps/reporting/` | `apps/corporate/` (`selectors.py`, `services.py`, `serializers.py`, `views.py`) | Regions, KPIs, shareholder portal, PDF board-pack/voucher/filing reports |

---

## 3. Segment 02 Internal Modularization Applied

```text
apps/operations/
├── models/
│   ├── __init__.py       # Re-exports all 33 models (app_label='operations' preserved)
│   ├── dining.py         # DiningSection, DiningTable, MenuCategory, MenuItem, DiningOrder, DiningOrderItem, KitchenStation, KOTTicket, KOTItem
│   ├── housekeeping.py   # HousekeepingTaskType, HousekeepingTask, LostAndFoundItem
│   ├── maintenance.py    # MaintenanceCategory, MaintenanceTicket, MaintenanceLog
│   ├── transport.py      # TransportVehicle, Driver, TransportTrip
│   ├── inventory.py      # StockCategory, StockItem, StockMovement, PurchaseOrder, PurchaseOrderItem
│   ├── spa.py            # SpaService, SpaAppointment
│   ├── security.py       # SecurityGateLog, CloakroomTicket
│   ├── banquets.py       # BanquetVenue, BanquetEvent
│   ├── channels.py       # OTAChannel, ChannelMapping
│   ├── hr.py             # StaffAttendance
│   └── events.py         # OperationalEvent
├── serializers/
│   ├── __init__.py
│   ├── dining.py
│   ├── housekeeping.py
│   └── facilities.py
├── services/
│   ├── __init__.py
│   ├── base.py
│   ├── dining.py
│   ├── events.py
│   ├── housekeeping.py
│   └── inventory.py
├── views/
│   ├── __init__.py
│   ├── helpers.py
│   ├── dining.py
│   ├── housekeeping.py
│   ├── maintenance_transport.py
│   └── facilities.py
├── selectors.py          # Reusable operations query builders
├── events.py             # OperationalEventService facade
├── consumers.py          # HMOSGatewayConsumer
├── routing.py            # WebSocket routes
├── admin.py              # Unfold admin registration
└── urls.py               # All 12 operational route groups
```

Additionally, dedicated `serializers.py` modules were extracted from `views.py` in:
- `apps/organizations/serializers.py`
- `apps/properties/serializers.py`
- `apps/rooms/serializers.py`
- `apps/guests/serializers.py`
- `apps/frontoffice/serializers.py`
- `apps/reservations/serializers.py` (+ `apps/reservations/selectors.py`)
- `apps/billing/serializers.py`
- `apps/payments/serializers.py`
- `apps/corporate/serializers.py`
