# Corporate Governance, Shareholders, Dynamic Pricing & Loyalty Architecture (Segment 12)

This document details the clean layered structure, canonical analytics formulas, permission boundaries, deterministic pricing rules, and domain dependencies for `apps/corporate`, `apps/pricing`, and `apps/loyalty`.

---

## 1. Module Structure

Each application follows clean separation across `models.py`, `selectors.py`, `services.py`, `serializers.py`, and `views.py` while preserving all existing API routes (`/api/v1/corporate/`, `/api/v1/executive/`, `/api/v1/shareholder/`, `/api/v1/pricing/`, `/api/v1/loyalty/`):

- **`apps/corporate`**: `selectors.py`, `services.py` (`CorporateAnalyticsService`, `CorporatePDFService`), `serializers.py`, `views.py`
- **`apps/pricing`**: `selectors.py`, `services.py` (`DynamicPricingService`), `serializers.py`, `views.py`
- **`apps/loyalty`**: `selectors.py`, `services.py` (`LoyaltyService`), `serializers.py`, `views.py`

---

## 2. Canonical Reporting Formulas (`CorporateAnalyticsService`)

All dashboard views (`CorporateKPIView`, `PropertyComparisonView`, `ExportBoardPackView`) derive metrics from one shared calculation helper using live authorized database rows (`Room`, `Reservation`, `Folio`, `PaymentRefund`, `ChargeEvent`, `GuestReview`):

- **Occupancy (%)**: `(occupied_rooms / total_rooms) * 100` rounded to 1 decimal (`0.0` when `total_rooms == 0`)
- **RevPAR**: `gross_revenue / total_rooms` (`Decimal` rounded half-up to 2 decimals; `0.0` when `total_rooms == 0`)
- **ADR**: `gross_revenue / effective_sold`, where `effective_sold` is `count(Reservation in IN_HOUSE/CHECKED_OUT)` (falling back to `occupied_rooms` if direct room-status occupancy exists without stay reservations; `0.0` when `effective_sold == 0`)
- **Net Revenue**: `max(0.00, sum(Folio.total_charges) - sum(PaymentRefund.amount where PROCESSED))`
- **GOPPAR**: Returns `None` (`expenseLedgerAvailable: False`) because OMNI HMOS does not maintain an operating-expense ledger model — no synthetic margin ratio is fabricated.
- **Revenue Mix**: Sums `ChargeEvent` records where `status='POSTED'` grouped across real `SOURCE_CHOICES` (`ROOM_RATE`, `POS_RESTAURANT`/`ROOM_SERVICE`/`MINIBAR`, `SPA`, `TRANSPORT`, `BANQUET`, `ACTIVITIES`/`LAUNDRY`/`DAMAGE`/`OTHER`). Percentage is `0.0` when grand total is `0.00`.
- **Empty States**: When zero authorized properties or rooms exist, `CorporateKPIView` returns `hasData: False` and `emptyStateReason` with zeroed metrics; `OccupancyTrendView` and `PropertyComparisonView` return `[]`.

---

## 3. Permission Scopes & Shareholder Perimeter

| Domain / Endpoint | Authorized Scope | Write Access | Shareholder Access & Restrictions |
| :--- | :--- | :--- | :--- |
| **Governance (`regions`, `property-groups`, `executive-assignments`)** | Organization | `SUPER_ADMIN`, `ORG_ADMIN` | Denied (`403`) |
| **Corporate / Executive Analytics** | Org + `assigned_properties` + `ExecutiveAssignment.assigned_regions` | Read-only analytics | Read-only strictly scoped to `ShareholderProfile.authorized_properties` (or org properties if unset) |
| **Shareholder Profile, Assets, Dividends, Certified Reports** | Own `ShareholderProfile` / Org Admins | `SUPER_ADMIN`, `ORG_ADMIN` | Read-only; own dividends/vouchers only (`404` on other shareholders); `is_certified=True` filings only |
| **Dynamic Pricing** | Org + Property (`room_type__property`) | `SUPER_ADMIN`, `ORG_ADMIN`, `CEO`, `PRESIDENT`, `VICE_PRESIDENT`, `OPERATIONS_DIRECTOR`, `PROPERTY_MANAGER` | Read-only (`403` on overrides/rules writes) |
| **Loyalty & Reviews** | Org + optional Property (`property__isnull=True` or authorized properties) | `SUPER_ADMIN`, `ORG_ADMIN`, `OPERATIONS_DIRECTOR`, `PROPERTY_MANAGER`, `FRONT_DESK` | Read-only (`403` on member enrollment, review responses, campaigns) |
| **Unrelated Guest / HR / Ops Write APIs** | Department/Property | Department staff | Denied (`403` on `guests`, `hr/reports`, all writes) |

---

## 4. Dynamic Pricing Priority & Conflict Rules (`DynamicPricingService`)

Effective rate resolution (`GET /api/v1/pricing/effective-rates/?date=YYYY-MM-DD`) evaluates active rules for each authorized `RoomType` in strict deterministic order:

1. **Manual Override (`is_manual_override=True`)** takes highest precedence when active within optional `[effective_from, effective_to]`.
2. **Lowest `priority` integer** (`priority >= 1`, e.g. `10` beats `100`).
3. **Most recently updated rule** (`-updated_at`, `-created_at`).
4. **Live Occupancy Fallback**: When no active rule applies, occupancy from real `Room` records (`occupied / total * 100`) selects the demand band (`>=85% SURGE x1.25`, `>=70% HIGH x1.15`, `>=40% NORMAL x1.00`, `<40% LOW x0.90`; `NORMAL x1.00` when 0 rooms configured).

Automated multiplier outputs are clamped to optional `[min_rate, max_rate]` bounds. Duplicate active rules sharing `(organization, room_type, demand_band, priority)` with overlapping date windows are rejected with HTTP `400`.

---

## 5. Domain Dependencies

```mermaid
flowchart LR
    common["common (tenancy, permissions, auditing, finance)"]
    orgs["apps.organizations"]
    props["apps.properties"]
    rooms["apps.rooms"]
    res["apps.reservations"]
    billing["apps.billing"]
    payments["apps.payments"]
    guests["apps.guests"]

    corp["apps.corporate"]
    price["apps.pricing"]
    loy["apps.loyalty"]

    corp --> common
    corp --> props
    corp --> rooms
    corp --> res
    corp --> billing
    corp --> payments
    corp --> loy

    price --> common
    price --> orgs
    price --> rooms

    loy --> common
    loy --> orgs
    loy --> props
    loy --> guests
```
