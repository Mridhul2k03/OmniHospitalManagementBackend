# Spa, Banquets & Event Management Architecture (Segment 10E)

## Supported Workflows

### Spa & Wellness (`apps/operations/`)
- **Catalog (`SpaService` / `/api/v1/spa/services/`)**: Property-scoped treatments (`category`, `duration_minutes`, `price`, `is_active`) managed via `SpaServiceManager`.
- **Appointments (`SpaAppointment` / `/api/v1/spa/appointments/`)**:
  - Associates optional `SpaService` (`serviceId`) and `GuestProfile` (`guestId`) within organization & property boundaries.
  - Validates `scheduledDateTime`, duration >= 5 minutes, non-negative amount, and prevents overlapping active (`booked`/`in_progress`) appointments for the same `therapistName` on the property.
  - Enforces appointment status transitions (`booked -> in_progress | completed | cancelled | no_show`, `in_progress -> completed | cancelled`).
  - **Billing**: Supports `postToFolio=True` during booking or `POST /api/v1/spa/appointments/<pk>/folio/` via `DepartmentBillingService(..., department='spa')` with `billed_charge_event` duplicate protection.

### Banquets & Events (`apps/operations/`)
- **Venues (`BanquetVenue` / `/api/v1/events/venues/`)**: Property-scoped event halls with cocktail, banquet, and theatre capacities, hourly rates, and availability checks (`/api/v1/events/venues/<pk>/availability/`).
- **Events (`BanquetEvent` / `/api/v1/events/`)**:
  - Enforces valid `startDate < endDate`, positive `attendeeCount`, and layout/maximum capacity limits against the selected `BanquetVenue`.
  - Uses row-level venue locking (`BanquetVenue.objects.select_for_update()`) to block overlapping confirmed or in-progress events on the same hall (`inquiry` records hold leads without blocking confirmed schedules until confirmed).
  - Enforces event status transitions (`inquiry -> confirmed | cancelled`, `confirmed -> in_progress | completed | cancelled`, `in_progress -> completed | cancelled`).
  - **Billing**: `GET /api/v1/events/<pk>/folio/` returns the Banquet Event Order (BEO) cost breakdown (`venueRental`, `catering`, `avEquipment`); `POST /api/v1/events/<pk>/folio/` posts the BEO total onto a same-property open master `Folio` (`department='banquet'`) with duplicate-billing protection.

---

## Remaining Feature Gaps (Not Implemented Without Approval)

1. **Dedicated Therapist Roster & Treatment Room Entities**: `therapist_name` is currently stored as a text attribute on `SpaAppointment` rather than a dedicated `SpaTherapist` employee schedule or treatment-room table.
2. **Event Room-Block Auto-Allocation**: `BanquetEvent.room_block_id` stores an external/reference identifier; automated multi-night group inventory holds linked directly to `AvailabilityService` remain outside Segment 10E scope.
3. **Custom Event BEO Line-Item Editor**: `EventsFolioView` computes proportional BEO breakdown percentages (`35%` venue, `58%` catering, `7%` AV) from `total_revenue` rather than storing itemized BEO catalog rows.
