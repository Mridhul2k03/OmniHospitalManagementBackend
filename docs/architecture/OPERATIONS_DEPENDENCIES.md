# Operations Domain Architecture & Dependencies (Segments 10A–10F)

This document inventories the modular domain layout inside `apps/operations`, cross-app dependencies, cycle prevention boundaries, and shared operational infrastructure following completion of Segments 10A through 10F.

---

## 1. Internal Domain Separation (`apps/operations/`)

All 11 operational subdomains remain cleanly partitioned into layer-specific packages (`models/`, `serializers/`, `selectors/`, `services/`, `views/`) while preserving Django app label `operations`, database table names, migration history (`0001`–`0008`), and `/api/v1/` API routes:

| Subdomain | Models (`apps/operations/models/`) | Serializers (`apps/operations/serializers/`) | Selectors (`apps/operations/selectors/`) | Services (`apps/operations/services/`) | Views (`apps/operations/views/`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Shared / Events** | `events.py` (`OperationalEventLog`) | — | — | `base.py`, `events.py` | `helpers.py` |
| **Dining (10A)** | `dining.py` (`DiningTable`, `MenuItem`, `DiningOrder`, `DiningOrderItem`) | `dining.py` | `dining.py` | `dining.py` | `dining.py` |
| **Kitchen (10A)** | `kitchen.py` (`KitchenOrderTicket`) | `kitchen.py` | `kitchen.py` | `kitchen.py` | `kitchen.py` |
| **Housekeeping (10B)** | `housekeeping.py` (`HousekeepingTask`, `LostAndFoundItem`) | `housekeeping.py` | `housekeeping.py` | `housekeeping.py` | `housekeeping.py` |
| **Maintenance (10B)** | `maintenance.py` (`MaintenanceTicket`) | `maintenance.py` | `maintenance.py` | `maintenance.py` | `maintenance.py` |
| **Transport (10C)** | `transport.py` (`TransportVendor`, `TransportVehicle`, `TransportTrip`) | `transport.py` | `transport.py` | `transport.py` | `transport.py` |
| **Security & Cloakroom (10C)** | `security.py` (`SecurityGateLog`, `CloakroomTicket`) | `security_cloakroom.py` | `security_cloakroom.py` | `security_cloakroom.py` | `security_cloakroom.py` |
| **Inventory & Procurement (10D)** | `inventory.py` (`InventoryCategory`, `StockItem`, `StockMovement`, `PurchaseOrder`, `PurchaseOrderItem`) | `inventory.py` | `inventory.py` | `inventory.py` | `inventory.py` |
| **Spa & Banquets (10E)** | `spa.py`, `banquets.py` | `spa_banquets.py` | `spa_banquets.py` | `spa_banquets.py` | `spa_banquets.py` |
| **OTA Channels & HR (10F)** | `channels.py` (`OTAChannel`, `ChannelMapping`), `hr.py` (`StaffAttendance`) | `channels_hr.py` | `channels_hr.py` | `channels.py`, `hr.py` | `channels_hr.py` |

**Compatibility Shims & Cleanup**:
- `views/maintenance_transport.py`, `views/facilities.py`, and `serializers/facilities.py` remain lightweight backward-compatible re-export modules pointing to the domain-specific submodules.
- Duplicate decimal parsing helpers (`_parse_decimal` / `_parse_dec`) across `services/dining.py`, `services/inventory.py`, and `services/spa_banquets.py` were consolidated into `apps/operations/services/base.py: parse_decimal`.
- The obsolete `apps/operations/selectors/operations.py` file was removed after `inventory.py` superseded it with zero remaining references.

---

## 2. Dependency Graph & Cycle Analysis

AST inspection across all 68 non-migration Python files in `apps/operations/` confirms **zero top-level internal circular imports**.

```mermaid
flowchart LR
    common["common (tenancy, auditing, finance, permissions, validators)"]
    accounts["apps.accounts"]
    props["apps.properties"]
    rooms["apps.rooms"]
    guests["apps.guests"]
    billing["apps.billing"]
    frontoffice["apps.frontoffice"]

    ops_models["apps.operations.models"]
    ops_serializers["apps.operations.serializers"]
    ops_selectors["apps.operations.selectors"]
    ops_services["apps.operations.services"]
    ops_views["apps.operations.views"]
    ops_ws["apps.operations.consumers & routing"]

    ops_models --> common
    ops_models --> accounts
    ops_models --> props
    ops_models --> guests

    ops_selectors --> ops_models
    ops_serializers --> ops_models
    ops_services --> ops_models
    ops_services --> ops_serializers
    ops_services --> common
    ops_services --> accounts
    ops_services --> rooms
    ops_services --> guests
    ops_services --> billing
    ops_services -. "lazy import (maintenance)" .-> frontoffice

    ops_views --> common
    ops_views --> ops_models
    ops_views --> ops_selectors
    ops_views --> ops_serializers
    ops_views --> ops_services

    ops_ws -. "lazy imports (connect/audit)" .-> common
    ops_ws -. "lazy imports (user/property)" .-> accounts
    ops_ws -. "lazy imports (property)" .-> props

    frontoffice -. "lazy imports (events/serializers/models)" .-> ops_services
    rooms -. "lazy import (HK/maintenance check)" .-> ops_models
```

---

## 3. Verified Deferred / Function-Level Imports

Potential circular dependencies between cooperating services and layers are explicitly decoupled using local imports at execution time:

1. **`apps/operations/services/kitchen.py` -> `apps/operations/services/dining.py`**: Defers `DiningService` synchronization inside `KitchenService` to avoid a top-level cycle with `services/dining.py` (which imports `services/kitchen.py` at module scope).
2. **`apps/operations/services/maintenance.py` -> `apps/frontoffice/services.py`**: Defers turnover housekeeping creation, while `apps/frontoffice/services.py` defers importing `apps.operations.models`, `apps.operations.services.events`, and `apps.operations.serializers`.
3. **`apps/operations/consumers.py` -> `apps.accounts.models`, `apps.properties.models`, `common.tenancy.access`, `common.auditing`**: Defers model/permission/audit imports inside WebSocket connection handlers for ASGI startup safety.
4. **`apps/rooms/views.py`, `common/pms_states.py`, `config/admin_dashboard.py` -> `apps.operations.models`**: Deferred model imports prevent app-registry startup cycles.

---

## 4. Segment 10F Boundaries (OTA Channels & Human Resources)

### OTA Channel Configuration (`services/channels.py`)
- **Local Configuration Only**: `ChannelConfigurationService` manages `OTAChannel` records (`configured`, `active`, `paused`, `error`, `is_enabled`) and `ChannelMapping` entries linking `Property`, `RoomType`, and optional `RatePlan` (`pms_rate_plan_id` / `ota_rate_code`) with strict organization and property ownership checks and positive `rateMultiplier` validation.
- **Explicit External Adapter Boundary**: `ExternalOTAAdapterInterface` and `get_external_ota_adapter` isolate external OTA transport from local PMS configuration. Because no external Booking.com/Expedia/Airbnb/Agoda API credentials or client adapters are configured, `POST /api/v1/channels/sync/` fails honestly with HTTP `501 Not Implemented` (`EXTERNAL_INTEGRATION_NOT_CONFIGURED`) instead of simulating fake synchronization state.

### Human Resources (`services/hr.py` & `serializers/channels_hr.py`)
- **Scoped Attendance Tracking**: `HRService` validates employee organization/property membership via `User` + `user_has_property_access`, blocks duplicate active `on_duty` clock-ins, enforces `ATTENDANCE_STATUS_TRANSITIONS` (`on_duty`, `break`, `off_duty`, `absent`), and generates property/department/date attendance summaries via `GET /api/v1/hr/reports/` (audited and restricted to authorized HR/management roles).
- **Employee PII Protection**: `serialize_staff_attendance` masks `employee` display names and omits `userId` when serialized for viewers outside `EMPLOYEE_PII_ROLES`.
