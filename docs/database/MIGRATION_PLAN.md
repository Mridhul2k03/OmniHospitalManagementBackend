# OMNI HMOS — Database Migration & Integrity Plan

---

## 1. Migration Governance Rules

1. **Zero Destructive History Edits**: Existing migration files are never deleted or squashed destructively.
2. **Existing Data Preservation**: All schema changes must remain backward-compatible with live rows (`condition=Q(idempotency_key__gt='')` for optional idempotency keys; non-null additions require safe defaults).
3. **Database Compatibility**: Production runs PostgreSQL (`psycopg`); local development and automated tests retain SQLite support (`db.sqlite3` / `test_db.sqlite3`).

---

## 2. Segment 03 Applied Migrations

| App | Migration | Operations | Safety Rationale |
| :--- | :--- | :--- | :--- |
| `billing` | `0002_folio_billing_fol_propert_76b82c_idx` | Add composite index on `Folio(property, status)` | Non-blocking index addition accelerating open-folio & night-audit lookups. |
| `reservations` | `0002_reservation_unique_reservation_per_property_idempotency_and_more` | Add `unique_reservation_per_property_idempotency` and `reservation_checkout_after_checkin` (`check_out_date > check_in_date`) | Resolves pre-existing pending migration drift and enforces date invariant at DB level. |
| `payments` | `0002_payment_payments_pa_propert_fffbc7_idx_and_more` | Add index `Payment(property, status, created_at)`, conditional unique constraint `unique_payment_per_property_idempotency`, and positive-amount `CheckConstraint`s on `Payment` & `PaymentRefund` | Prevents concurrent duplicate idempotent payments and enforces financial amount positivity at DB level. |

---

## 3. PostgreSQL vs. SQLite Concurrency & Locking Semantics

- **PostgreSQL (Production)**:
  - `AvailabilityService.lock_inventory()`, `AvailabilityService.release_inventory()`, `PaymentService.process_refund()`, `HousekeepingService.update_task_status()`, `InventoryService.adjust_stock()`, `OTPService.verify_otp()`, and `OperationalEventService.emit()` rely on `select_for_update()` inside `transaction.atomic()`.
  - PostgreSQL enforces true **row-level pessimistic locks** (`SELECT ... FOR UPDATE`), serializing concurrent mutations on the same room-date inventory row, payment row, or sequence counter without blocking unrelated rows.
- **SQLite (Local Development / Unit Tests)**:
  - SQLite does **not** support true row-level locking via `FOR UPDATE`; Django's SQLite backend treats `select_for_update()` as a no-op and relies on database-level write transactions (`BEGIN IMMEDIATE` / file lock).
  - Consequently, multi-worker concurrency tests for double-booking and race conditions must be validated against PostgreSQL in staging/CI before production release.

---

## 4. Segments 04–14 Applied Migrations (Complete History Preserved)

All 15 domain apps plus Django built-ins and `token_blacklist` are cleanly migrated with zero unapplied drift (`manage.py makemigrations --check --dry-run` -> `No changes detected`):

| App | Migrations Applied | Key Additions |
| :--- | :--- | :--- |
| `accounts` | `0001` – `0005` | `User`, `RegistrationOTP`, `assigned_properties` M2M, `token_version`, `UserRoleAssignment` |
| `organizations` | `0001` – `0002` | `Organization`, `SubscriptionPlan`, `OrganizationSubscription`, `SubscriptionBillingRecord` |
| `platform_admin` | `0001` | `PlatformAuditLog` |
| `properties` | `0001` – `0002` | `Property`, `Building`, `Floor` |
| `rooms` | `0001` – `0003` | `RoomAmenity`, `RoomType`, `Room`, `RatePlan`, `RoomRate` non-negative check constraints |
| `availability` | `0001` – `0002` | `RoomAvailability` non-negative & locked-rooms check constraints |
| `guests` | `0001` | `GuestProfile` |
| `reservations` | `0001` – `0002` | `Reservation`, `ReservationRoom`, idempotency & date check constraints |
| `frontoffice` | `0001` | `StayLog` |
| `billing` | `0001` – `0003` | `Folio`, `ChargeEvent`, `Invoice`, `DISCOUNT`/`ADJUSTMENT`/`TAX`/`TRANSPORT` sources |
| `payments` | `0001` – `0002` | `Payment`, `PaymentRefund`, idempotency & positive-amount check constraints |
| `corporate` | `0001` – `0003` | `Region`, `PropertyGroup`, `ExecutiveAssignment`, `ShareholderProfile` (`authorized_properties` M2M), `DividendDistribution`, `FinancialReport` |
| `pricing` | `0001` – `0002` | `DynamicPricingRule` (`priority`, `is_active`, date window, `min_rate`/`max_rate`, check constraints) |
| `loyalty` | `0001` – `0002` | `LoyaltyMember`, `GuestReview`, `PromoCampaign` (optional `property`/`guest` FKs, rating/discount/nonneg constraints) |
| `operations` | `0001` – `0009` | Property scoping across dining/HK/maintenance/transport/security/inventory/spa/banquets/channels/HR, non-negative stock constraints, folio billing links, and durable `OperationalEvent` transactional outbox fields (`event_version`, `idempotency_key`, `delivery_status`, `delivery_attempts`) |

---

## 5. Database Backup & Recovery Verification Procedures

1. **PostgreSQL Logical Backup (`pg_dump`)**:
   ```bash
   pg_dump -Fc --no-owner --no-acl -h "$DB_HOST" -U "$DB_USER" "$DB_NAME" > "omni_hmos_$(date +%Y%m%d_%H%M%S).dump"
   ```
2. **Pre-Migration Checklist**: Run `pg_dump`, run `python manage.py migrate --plan`, then apply `python manage.py migrate --noinput`.
3. **Recovery / Restore (`pg_restore`)**:
   ```bash
   pg_restore --clean --if-exists --no-owner -h "$DB_HOST" -U "$DB_USER" -d "$DB_NAME" omni_hmos_backup.dump
   ```
