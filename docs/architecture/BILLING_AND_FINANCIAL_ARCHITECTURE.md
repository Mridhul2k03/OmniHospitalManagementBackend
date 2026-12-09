# Billing and Financial Architecture (Segment 09)

## Overview

The OMNI HMOS financial domain unifies guest billing, departmental charge capture, payments, refunds, formal invoice generation, night audit reconciliation, and general ledger CSV exports across three primary modules:

- `common/finance/__init__.py` — Decimal-only currency precision & rounding policy (`ROUND_HALF_UP`).
- `apps/billing/` — Unified `Folio`, `ChargeEvent`, `Invoice`, `FolioService`, `ChargeEventService`, `DepartmentBillingService`, `FolioViewSet`, `ChargeEventViewSet`, and `GLExportView`.
- `apps/payments/` — `Payment`, `PaymentRefund`, `PaymentService`, and `PaymentViewSet`.

All financial operations preserve full audit trails (`AuditEvent`), maintain strict organization/property tenant boundaries (`TenantScopedModel`), prevent direct destructive mutation (`PUT`/`PATCH`/`DELETE` blocked with HTTP `405 FINANCIAL_IMMUTABLE`), and execute balance mutations inside atomic transactions with row-level locking (`select_for_update()`).

---

## Monetary Precision & Rounding Policy

Implemented in `common/finance/__init__.py`:

| Currency Class | Decimal Places | Example Currencies | Helper |
|---|---|---|---|
| Standard (Default) | 2 decimal places (`0.01`) | `USD`, `EUR`, `GBP`, `INR` | `currency_quantum()` |
| Zero-Decimal | 0 decimal places (`1`) | `JPY`, `KRW`, `VND` | `ZERO_DECIMAL_CURRENCIES` |
| Three-Decimal | 3 decimal places (`0.001`) | `BHD`, `JOD`, `KWD`, `OMR`, `TND` | `THREE_DECIMAL_CURRENCIES` |

- Rounding Mode: `decimal.ROUND_HALF_UP` across all charge, tax, discount, adjustment, payment, refund, and folio balance calculations (`quantize_money`).
- Validation: `assert_positive_money` enforces finite positive values after quantization.

---

## Unified Guest Folio & Department Billing Flow

```mermaid
flowchart LR
    subgraph Departments
        RM[Room / Front Office]
        DN[Dining POS]
        SP[Spa & Wellness]
        TR[Transport Trips]
        OT[Other / Banquets / Minibar]
    end

    RM --> DBS[DepartmentBillingService]
    DN --> DBS
    SP --> DBS
    TR --> DBS
    OT --> DBS

    DBS --> CES[ChargeEventService.post_charge_event]
    CES -->|select_for_update + idempotency_key| CE[(ChargeEvent: POSTED)]
    CE -->|recalculate_balance| FOL[(Folio)]

    FOL -->|Discount / Adjustment| ADJ[ChargeEventService.post_discount / post_adjustment]
    ADJ --> CE
    FOL -->|Void| VOID[ChargeEventService.void_charge_event]
    VOID -->|status=VOIDED| FOL

    FOL -->|Single / Split Tender| PAY[PaymentService.record_payment / record_split_payments]
    PAY -->|select_for_update| PMT[(Payment: PAID)]
    PMT -->|Refund <= net paid| REF[PaymentService.process_refund]
    REF --> PMT
    REF --> FOL

    FOL -->|Formal Snapshot| INV[FolioService.generate_invoice]
    FOL -->|Balance == 0.00| CLOSE[FolioService.close_folio]
    FOL -->|Aggregate OPEN Folios| NA[Night Audit]
    FOL -->|CSV Export| GL[GLExportView]
```

### Supported Charge Sources (`ChargeEvent.SOURCE_CHOICES`)

- `ROOM_RATE`
- `POS_RESTAURANT`
- `ROOM_SERVICE`
- `MINIBAR`
- `LAUNDRY`
- `SPA`
- `TRANSPORT`
- `BANQUET`
- `ACTIVITIES`
- `DAMAGE`
- `TAX`
- `DISCOUNT` (stored as negative credit, always reducing folio total charges)
- `ADJUSTMENT` (signed correction; optionally linked via `reference_event` FK)
- `OTHER`

### Controlled Department Billing Entry Point

All billable operational modules route folio postings through `DepartmentBillingService` (`apps/billing/services.py`):

- `resolve_open_folio(user, room_number=None, folio_id=None, property_obj=None)` — resolves tenant-scoped `OPEN`/`SETTLED` folios by explicit `folio_id` or allocated room reservation without leaking across properties.
- `post_department_charge(...)` — maps operational department keys (`dining`, `spa`, `transport`, `room`, `banquet`, `minibar`, `laundry`, `activities`, `damage`, `tax`, `discount`, `adjustment`) to controlled `ChargeEventService.post_charge_event` calls.
- Wired views:
  - `DiningOrderFolioView` (`apps/operations/views/dining.py`)
  - `SpaAppointmentsView` (`apps/operations/views/facilities.py`, when `postToFolio=True`)
  - `TransportTripsView` (`apps/operations/views/maintenance_transport.py`, when `postToFolio=True`)

---

## Financial Concurrency, Idempotency & Integrity Rules

1. **Row-Level Locking & Transactions**:
   - `ChargeEventService.post_charge_event`, `ChargeEventService.void_charge_event`, `FolioService.close_folio`, `FolioService.generate_invoice`, `PaymentService.record_payment`, `PaymentService.record_split_payments`, and `PaymentService.process_refund` execute within `transaction.atomic()` and lock the parent `Folio` (and `Payment`/`ChargeEvent` where applicable) via `select_for_update()`.
   - On PostgreSQL, `select_for_update()` enforces row serialization across concurrent workers; SQLite dev/testing relies on transaction serialization.
2. **Idempotency**:
   - Unique per-property idempotency constraints exist on both `ChargeEvent` (`unique_charge_per_property_idempotency`) and `Payment` (`unique_payment_per_property_idempotency`), checked under row lock before insertion.
3. **Closed / Suspended Folio Protection**:
   - `ChargeEventService.post_charge_event` and `PaymentService.record_payment` reject `CLOSED` and `SUSPENDED` folios.
   - `ChargeEventService.void_charge_event` rejects `CLOSED` folios (requiring adjustment/refund workflows instead).
4. **Over-Refund Prevention**:
   - `PaymentService.process_refund` locks both `Payment` and `Folio`, rejects non-settled (`FAILED`, `PENDING`, `REFUNDED`) payments, verifies `0 < refund_amount <= remaining_refundable`, and transitions `Payment.status` to `PARTIALLY_REFUNDED` or `REFUNDED`.
5. **Financial Immutability**:
   - `FolioViewSet` (`update`, `partial_update`, `destroy`) and `PaymentViewSet` (`update`, `partial_update`, `destroy`) return `405 Method Not Allowed` (`FINANCIAL_IMMUTABLE`).
   - Direct adjustments and discounts require financial/management roles (`SUPER_ADMIN`, `ORG_ADMIN`, `OPERATIONS_DIRECTOR`, `PROPERTY_MANAGER`, `ACCOUNTANT`) via `POST /api/v1/billing/folios/{id}/adjustments/` (or `/api/v1/folios/{id}/adjustments/`).
6. **Database Constraints**:
   - `Folio.balance == total_charges - total_payments` recalculated atomically.
   - `Invoice` enforces non-negative `subtotal`, `tax`, and `total` check constraints (`invoice_nonneg_subtotal`, `invoice_nonneg_tax`, `invoice_nonneg_total`).

---

## Endpoints Summary

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/folios/` & `/api/v1/billing/folios/` | `GET`, `POST` | List/retrieve/create folios (`PUT`/`PATCH`/`DELETE` blocked with `405`) |
| `/api/v1/folios/{id}/charges/` | `POST` | Post idempotent itemized charge event |
| `/api/v1/folios/{id}/void-charge/` | `POST` | Void a posted charge with mandatory audit reason |
| `/api/v1/folios/{id}/adjustments/` | `POST` | Post authorized `DISCOUNT` or `ADJUSTMENT` |
| `/api/v1/folios/{id}/payments/` | `POST` | Record single payment or atomic `tenders` split payment |
| `/api/v1/folios/{id}/generate-invoice/` | `POST` | Persist formal `Invoice` record from posted charges |
| `/api/v1/folios/{id}/invoice-pdf/` | `GET` | Render downloadable PDF invoice summary |
| `/api/v1/folios/{id}/close/` | `POST` | Close settled folio (`balance <= 0.00`) |
| `/api/v1/folios/night-audit/` | `POST` | Aggregate open folio daily charges, payments, receivables |
| `/api/v1/finance/gl-export/` & `/api/v1/billing/gl-export/` | `GET` | Download General Ledger CSV with revenue, tax, discount, payment, and refund entries |
| `/api/v1/payments/` | `GET`, `POST` | List/retrieve/record payments (`PUT`/`PATCH`/`DELETE` blocked with `405`) |
| `/api/v1/payments/split/` | `POST` | Atomic multi-tender split payment settlement |
| `/api/v1/payments/{id}/refund/` | `POST` | Partial or full payment refund with over-refund protection |
