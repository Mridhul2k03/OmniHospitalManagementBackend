# Core Property Management System (PMS) Lifecycle & Concurrency Architecture

**Document Status**: Segment 08 Deliverable  
**Domains**: `properties`, `rooms`, `availability`, `guests`, `reservations`, `frontoffice`, `billing`, `operations.housekeeping`

---

## 1. End-to-End Guest & Room Lifecycle

```mermaid
flowchart LR
    A["Availability Search<br/>(Read-Only GET)"] --> B["Reservation<br/>(CONFIRMED / Inventory Locked)"]
    B --> C["Check-In & Room Assignment<br/>(Room -> OCCUPIED, Folio OPEN, StayLog)"]
    C --> D["In-House Stay & Transfers<br/>(Guest Services & Folio Charges)"]
    D --> E["Folio Settlement<br/>(Payments <= Balance 0.00)"]
    E --> F["Check-Out<br/>(CHECKED_OUT, Folio CLOSED, Room -> DIRTY)"]
    F --> G["Housekeeping Turnover<br/>(dirty -> cleaning_started -> inspection -> ready)"]
    G --> H["Room Ready<br/>(Room -> AVAILABLE)"]
```

### Centralized State Machines ([common/pms_states.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/pms_states.py))

```mermaid
stateDiagram-v2
    [*] --> PENDING
    [*] --> CONFIRMED
    PENDING --> CONFIRMED
    PENDING --> IN_HOUSE
    PENDING --> CANCELLED
    PENDING --> NO_SHOW
    CONFIRMED --> IN_HOUSE
    CONFIRMED --> CANCELLED
    CONFIRMED --> NO_SHOW
    IN_HOUSE --> CHECKED_OUT
    CHECKED_OUT --> [*]
    CANCELLED --> [*]
    NO_SHOW --> [*]
```

- **Room Status Guard (`validate_room_transition`)**: `OCCUPIED` rooms may only transition to `DIRTY` through authorized check-out or room transfer workflows—never directly to `AVAILABLE` via manual override.
- **Transactional Checkout Handoff (`FrontOfficeService.check_out`)**: Atomically verifies `Folio.balance == 0.00`, closes the folio, transitions `Reservation` to `CHECKED_OUT`, sets `Room.status = 'DIRTY'`, closes `StayLog`, and dispatches an open `'dirty'` `HousekeepingTask` so housekeeping completion restores `Room.status = 'AVAILABLE'`.

---

## 2. Reservation & Availability Concurrency Engine

1. **Read-Only Search (`GET /api/v1/availability/search/`)**: Validates UUIDs, date order (`check_out > check_in`), adult count (`>= 1`), and active `Property`, querying `RoomAvailability` with zero database writes.
2. **Double-Layer Atomic Locking (`AvailabilityService.lock_inventory`)**:
   - Acquires row locks via `select_for_update()` for strict transaction serialization on **PostgreSQL**.
   - Performs an atomic conditional SQL `UPDATE` (`filter(available_rooms__gte=requested_count).update(available_rooms=F('available_rooms') - requested_count, locked_rooms=F('locked_rooms') + requested_count)`) verifying exact matched night count—preventing double-decrements or negative inventory even under concurrent SQLite development/test execution.
3. **Database Check Constraints**:
   - `RoomAvailability` ([apps/availability/models.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/availability/models.py)): `avail_nonneg_available`, `avail_nonneg_locked`, `avail_not_exceeding_total` (migration `availability.0002`).
   - `RoomType` & `RoomRate` ([apps/rooms/models.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/rooms/models.py)): `room_type_nonneg_base_price`, `room_type_valid_occupancy`, `room_rate_nonneg_rate` (migration `rooms.0003`).
4. **Idempotency, Group Bookings & Modifications ([apps/reservations/services.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/reservations/services.py))**:
   - Deduplicates retries via locked `(property, idempotency_key)` uniqueness constraint.
   - Prevents overlapping physical room assignments via `AvailabilityService.check_physical_room_conflict`.
   - Supports multi-room group bookings (`room_count` / `quantity`).
   - `modify_reservation()` releases prior dates/category and locks updated dates/category inside one atomic transaction (rolling back cleanly if sold out), while `cancel_reservation()` restores inventory clamped between `0` and `total_rooms`.

---

## 3. Guest Identity Document & PII Protection

Implemented in [apps/guests/serializers.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/guests/serializers.py):

- Exposes `masked_id_document` (e.g., `****5678`) cleanly for audit/display.
- Automatically masks `id_document_number` in API payloads when the caller does not hold an authorized front-office/management ID-verification role (`SUPER_ADMIN`, `ORG_ADMIN`, `OPERATIONS_DIRECTOR`, `PROPERTY_MANAGER`, `FRONT_DESK`).
