# OMNI HMOS — Module Dependencies

This document maps all observed Python import dependencies across `apps/`, `common/`, and `config/` (excluding `migrations/` and `__pycache__/`).

---

## 1. Inter-App Dependency Matrix (Observed Imports)

| Source Module | Direct Dependencies (`apps.*` & `common`) |
| :--- | :--- |
| `apps.accounts` | `common`, `apps.organizations` |
| `apps.availability` | `apps.rooms` |
| `apps.billing` | `common`, `apps.payments` *(plus FK strings to `properties`, `reservations`, `guests`, `accounts`)* |
| `apps.corporate` | `common`, `apps.billing`, `apps.loyalty`, `apps.properties`, `apps.reservations`, `apps.rooms` *(plus FK strings to `accounts`, `organizations`)* |
| `apps.frontoffice` | `common`, `apps.billing`, `apps.reservations`, `apps.rooms` *(plus FK strings to `properties`, `guests`, `accounts`)* |
| `apps.guests` | `common` *(plus FK strings to `organizations`, `accounts`)* |
| `apps.loyalty` | `apps.organizations` |
| `apps.operations` | `common`, `apps.accounts`, `apps.billing`, `apps.guests`, `apps.properties`, `apps.rooms` |
| `apps.organizations` | `common`, `apps.accounts` |
| `apps.payments` | `common`, `apps.billing` *(plus FK strings to `properties`, `reservations`, `guests`, `accounts`)* |
| `apps.platform_admin` | `apps.accounts`, `apps.organizations`, `apps.properties`, `apps.rooms` |
| `apps.pricing` | `common`, `apps.organizations`, `apps.rooms` |
| `apps.properties` | `common` *(plus FK strings to `corporate`)* |
| `apps.reservations` | `common`, `apps.availability`, `apps.frontoffice`, `apps.guests`, `apps.properties`, `apps.rooms` |
| `apps.rooms` | `common`, `apps.frontoffice`, `apps.properties` |
| `common` | `apps.organizations` *(inside `common.tenancy.middleware.TenantContextMiddleware`)* |
| `config` | `apps.accounts`, `apps.billing`, `apps.corporate`, `apps.operations`, `apps.organizations`, `apps.payments`, `apps.properties`, `apps.reservations`, `apps.rooms` |

---

## 2. Dependency Graph & Cycles

```mermaid
flowchart LR
    common["common"]
    orgs["apps.organizations"]
    accts["apps.accounts"]
    props["apps.properties"]
    rooms["apps.rooms"]
    avail["apps.availability"]
    guests["apps.guests"]
    res["apps.reservations"]
    fo["apps.frontoffice"]
    bill["apps.billing"]
    pay["apps.payments"]
    ops["apps.operations"]
    corp["apps.corporate"]
    price["apps.pricing"]
    loy["apps.loyalty"]
    plat["apps.platform_admin"]

    common -->|"lazy import"| orgs
    accts --> common
    accts <-->|"CYCLE 1"| orgs
    props --> common
    rooms --> common
    rooms --> props
    avail --> rooms
    guests --> common
    res --> avail
    res --> guests
    res --> props
    res --> rooms
    res <-->|"CYCLE 2"| fo
    rooms <-->|"CYCLE 3"| fo
    fo --> bill
    bill <-->|"CYCLE 4"| pay
    ops --> accts
    ops --> bill
    ops --> guests
    ops --> props
    ops --> rooms
    corp --> bill
    corp --> loy
    corp --> props
    corp --> res
    corp --> rooms
    price --> orgs
    price --> rooms
    loy --> orgs
    plat --> accts
    plat --> orgs
    plat --> props
    plat --> rooms
```

---

## 3. Detailed Cycle & Coupling Analysis

### Cycle 1: `apps.accounts` <-> `apps.organizations`
- `apps.accounts.models` / `views.py` references `organizations.Organization` (`User.organization` FK, `RegisterView` org creation, `SwitchTenantView`, `TenantViewSet`).
- `apps.organizations.views` (`OrganizationViewSet.create` line 52) lazy-imports `from apps.accounts.models import User` to bootstrap an `ORG_ADMIN` user.
- **Architectural Issue**: Admin user provisioning on org creation duplicates `PlatformTenantCreateSerializer` (`apps.platform_admin`) and couples `organizations` back into `accounts`.

### Cycle 2: `apps.frontoffice` <-> `apps.reservations`
- `apps.frontoffice.views` and `apps.frontoffice.services` import `apps.reservations.models.Reservation`.
- `apps.reservations.views` (`ReservationViewSet.create`, `check_in`, `check_out`, `_perform_digital_checkin`) and `apps.reservations.wizard_views` (`CheckInWizardView`) lazy-import `apps.frontoffice.services.FrontOfficeService` and `apps.frontoffice.models.StayLog`.
- **Architectural Issue**: Check-in/out orchestration is duplicated and split across both apps instead of residing cleanly in a single application/workflow layer.

### Cycle 3: `apps.frontoffice` <-> `apps.rooms`
- `apps.frontoffice.models` and `apps.frontoffice.services` depend on `apps.rooms.models.Room`.
- `apps.rooms.views` (`RoomViewSet.transfer`, lines 180-184) lazy-imports `apps.frontoffice.models.StayLog` and `apps.frontoffice.services.FrontOfficeService`.
- **Architectural Issue**: A room-resource ViewSet should not orchestrate guest stay transfers; that responsibility belongs in `frontoffice`.

### Cycle 4: `apps.billing` <-> `apps.payments`
- `apps.billing.models` (`Folio.recalculate_balance`, line 49) lazy-imports `apps.payments.models.PaymentRefund`; `apps.billing.views` (`FolioViewSet.settle_payment` and `PaymentSerializer`) imports `apps.payments.models.Payment` and `apps.payments.services.PaymentService`.
- `apps.payments.models`, `views.py`, and `services.py` depend on `apps.billing.models.Folio` (and `PaymentService` invokes `folio.recalculate_balance()`).
- **Architectural Issue**: Mutual dependency between ledger charges (`billing`) and settlement (`payments`), plus duplicate `PaymentSerializer` definitions causing OpenAPI schema collisions.

### Layering Inversion: `common` -> `apps.organizations`
- `common/tenancy/middleware.py` imports `from apps.organizations.models import Organization` inside `process_request`. While lazy-imported, shared infrastructure in `common/` is directly coupled to a concrete app model rather than a configured tenant model/resolver hook.

### Schema-Level Cross-App Foreign Keys (via string refs)
- `properties.Property.region` -> `corporate.Region` (`SET_NULL`), while `corporate` also imports `properties.Property` in views (indirect conceptual cycle between physical property hierarchy and corporate grouping).
- `operations` acts as a sink depending on `accounts`, `billing`, `guests`, `properties`, `rooms`, and `organizations` (`TenantScopedModel`).

---

## 4. Segment 03–14 Modularization & Remediation Status

- **`apps.operations` Internal Modularity**: Partitioned cleanly into domain-specific `models/`, `serializers/`, `selectors/`, `services/`, and `views/` modules; AST analysis verified **zero top-level internal circular imports** across all operational submodules (see `OPERATIONS_DEPENDENCIES.md`).
- **Centralized Shared Boundaries**: Added `common/permissions/policy.py`, `common/tenancy/access.py`, `common/pms_states.py`, `common/finance/`, `common/auditing/`, `common/storage/`, and `common/openapi.py` so domain views/services share canonical invariants without cross-app duplication.
- **Preserved App Boundaries**: Cycles 1–4 (`accounts`<->`organizations`, `reservations`<->`frontoffice`<->`rooms`, `billing`<->`payments`) remain safely decoupled at import time via function-local imports so existing `app_label`s and migration chains remain untouched.
