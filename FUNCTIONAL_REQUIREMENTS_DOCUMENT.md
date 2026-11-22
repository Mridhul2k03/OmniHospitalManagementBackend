# Functional Requirements Document (FRD)
## Omni Hospitality Management Operating System (HMOS)

---

### Document Control & Metadata

| Attribute | Specification |
| :--- | :--- |
| **Document Title** | Functional Requirements Document — Omni Hospitality Management Operating System |
| **Document ID** | HMOS-FRD-2026-V1.0 |
| **Version** | 1.0.0 (Release-Ready Baseline) |
| **Status** | Approved / Architecture Baseline |
| **Target System** | OmniHospitalManagementBackend & OmniHospitalManagementFrontend |
| **Backend Stack** | Python 3.12+, Django 5.x, Django REST Framework, Django Channels (WebSockets), Redis, PostgreSQL/SQLite |
| **Frontend Stack** | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, Axios |
| **Audience** | Product Managers, Solution Architects, Backend/Frontend Engineers, QA Leads, Hospitality Operations Executives |

---

## 1. Executive Summary & System Vision

### 1.1 Purpose
The **Omni Hospitality Management Operating System (HMOS)** is an enterprise-grade, multi-tenant hospitality ERP and Property Management System (PMS). Unlike conventional, single-purpose reservation engines, HMOS unifies end-to-end hotel operations into a single distributed, real-time operating platform.

### 1.2 System Scope & Core Value Proposition
HMOS manages the complete guest and enterprise lifecycle across single properties, boutique groups, and multi-national hotel conglomerates:
- **Central Reservation System (CRS) & Front Office:** High-velocity booking engine, dynamic room inventory, contactless check-in/out, and room transfers.
- **Unified Financial Ledger:** Real-time multi-outlet folio posting (restaurant, room service, spa, laundry, damage charges) with automatic balance recalculation, multi-gateway payments, and General Ledger (GL) export.
- **Real-Time Operations:** Interactive dining POS, automated Kitchen Order Tickets (KOT) with Kitchen Display System (KDS), housekeeping dispatch with digital inspection checklists, and maintenance work orders.
- **Facilities & Logistics:** Fleet & chauffeur dispatch, spa appointment scheduling, security gate visitor logging, cloakroom/luggage tracking, and inventory stock procurement.
- **Enterprise Governance:** Multi-tenant SaaS administration, regional executive assignment, dynamic revenue management, guest loyalty tiers, and read-only shareholder portal with automated dividend reporting.

---

## 2. Global Architecture & Foundational Principles

### 2.1 Multi-Tenant Isolation Model
HMOS operates on a **Shared-Database, Row-Level Tenant Isolation** architecture (Recipe B):
1. **Tenant Identification:** Handled per HTTP request via the `X-Tenant-ID` header or `omni_tenant_id` cookie, resolved to an `Organization` record via `TenantMiddleware`.
2. **Data Model Scoping:** All operational models inherit from `TenantScopedModel`, which automatically binds records to the active `Organization` and indexes `organization_id`.
3. **Thread-Safe Scoped Querysets:** Model managers inherit from `TenantScopedManager`. Standard queries automatically apply `WHERE organization_id = :active_tenant`, preventing cross-tenant data leaks. Unscoped queries are restricted to explicit SuperAdmin or background batch routines (`.unscoped()`).
4. **Soft Deletion:** Core entities inherit `SoftDeletableModel`, preventing catastrophic cascading physical deletes and maintaining full auditability.

```
                      ┌──────────────────────────────────────┐
                      │   Client Request (HTTP/WebSocket)    │
                      └──────────────────┬───────────────────┘
                                         │  Header: X-Tenant-ID / Bearer Token
                                         ▼
                      ┌──────────────────────────────────────┐
                      │    TenantMiddleware / Auth Guard     │
                      └──────────────────┬───────────────────┘
                                         │  Injects request.tenant
                                         ▼
                      ┌──────────────────────────────────────┐
                      │   TenantScopedManager (QuerySet)    │
                      │   WHERE organization = request.tenant│
                      └──────────────────┬───────────────────┘
                                         │
                 ┌───────────────────────┴───────────────────────┐
                 ▼                                               ▼
     ┌───────────────────────┐                       ┌───────────────────────┐
     │  Tenant A (Data Rows) │                       │  Tenant B (Data Rows) │
     └───────────────────────┘                       └───────────────────────┘
```

### 2.2 Dual-Mode Authentication & Security
1. **JWT Dual-Mode:** Authentication supports HttpOnly Secure cookies (`access_token`, `refresh_token`) for browser clients, with fallback to `Authorization: Bearer <token>` for API integrations and headless clients.
2. **Two-Factor Authentication (2FA):** Privileged executive and financial roles (Super Admin, Org Admin, President, VP, Accountant) enforce Time-based One-Time Passwords (TOTP).
3. **Standard Response Envelope:** All JSON responses adhere to a uniform structure:
   ```json
   {
     "success": true,
     "data": {},
     "meta": { "timestamp": "2026-10-20T10:00:00Z" }
   }
   ```
4. **Real-Time WebSocket Gateway:** Django Channels WebSocket layer (`/ws/`) provides instant multi-client state synchronization for Kitchen Displays, Housekeeping status changes, and Front Desk arrivals.

---

## 3. User Roles & Permission Matrix (RBAC)

The system enforces 20 granular role classifications:

| Role Identifier | Role Name | Scope & Primary Responsibilities |
| :--- | :--- | :--- |
| `SUPER_ADMIN` | Platform Super Admin | Cross-tenant platform oversight, tenant provisioning, subscription lifecycle, global audit logs. |
| `ORG_ADMIN` | Organization Administrator | Complete organization-level administration, property setup, staff onboarding, financial policies. |
| `PRESIDENT` / `CEO` | Executive Leadership | High-level portfolio analytics, KPI performance oversight, regional reporting, dividend approvals. |
| `VICE_PRESIDENT` | VP of Hospitality | Regional operational oversight, brand standard auditing, multi-property performance monitoring. |
| `OPERATIONS_DIRECTOR`| Director of Operations | Day-to-day oversight across rooms, dining, facilities, guest satisfaction, and SLA compliance. |
| `SHAREHOLDER` | Shareholder / Investor | Strictly **Read-Only** access to corporate KPI dashboards, financial statements, and dividend allocations. |
| `PROPERTY_MANAGER` | Property General Manager | Single or multi-property management, daily room inventory, staff allocation, rate overrides. |
| `FRONT_DESK` | Front Office Agent | Check-in, check-out, room assignment, key-card issuance, folio postings, guest inquiries. |
| `HOUSEKEEPING` | Housekeeper / Attendant | Room turnover, cleanliness status reporting (`DIRTY`, `CLEAN`, `INSPECTED`), lost & found logging. |
| `RESTAURANT_POS` | F&B / Wait Staff | Table status management, order entry, guest charge routing to room folios, dining bill printing. |
| `CHEF_KITCHEN` | Kitchen Staff / Line Chef | Kitchen Display System (KDS), Kitchen Order Ticket (KOT) management, item status transitions. |
| `MAINTENANCE` | Engineering Technician | Preventive maintenance, guest room repair tickets, HVAC/facility fault remediation. |
| `ACCOUNTANT` | Financial Controller | Folio audit, payment reconciliation, chargeback dispute handling, invoice generation, GL export. |
| `HR` | Human Resources Staff | Staff directory, shift scheduling, attendant rostering, employee records management. |
| `SECURITY_STAFF` | Gate & Security Officer | Visitor vehicle logging, guest entry/exit validation, property perimeter security. |
| `TRANSPORT_DISPATCHER`| Logistics Dispatcher | Fleet assignment, chauffeur routing, guest airport transfers, flight arrival tracking. |
| `DRIVER` | Chauffeur / Driver | Chauffeur trip acceptance, live status updates (`DISPATCHED`, `IN_TRANSIT`, `COMPLETED`). |
| `TRANSPORT_VENDOR` | External Transport Partner | Restricted vendor portal for executing outsourced chauffeur assignments. |
| `GUEST` | Hotel Guest / Consumer | Public booking portal, reservation lookup, digital concierge, loyalty points, feedback submission. |

---

## 4. Comprehensive Functional Requirements by Module

```
                                  ┌──────────────────────────────┐
                                  │   Platform Control Center    │
                                  └──────────────┬───────────────┘
                                                 │
                   ┌─────────────────────────────┼─────────────────────────────┐
                   ▼                             ▼                             ▼
       ┌───────────────────────┐     ┌───────────────────────┐     ┌───────────────────────┐
       │ Multi-Property CRS    │     │ Operations & F&B      │     │ Unified Financials    │
       │ • Properties & Rooms  │     │ • Tables & Dining POS │     │ • Master Folios       │
       │ • Availability Engine │     │ • KOT & Kitchen Display│     │ • Multi-Source Charges│
       │ • Rates & Pricing     │     │ • Housekeeping Tasks  │     │ • Payment Gateways    │
       │ • Front Desk Check-in │     │ • Maintenance & Fleet │     │ • Invoicing & GL      │
       └───────────────────────┘     └───────────────────────┘     └───────────────────────┘
```

---

### Module 1: Platform Administration & SaaS Multi-Tenancy (`apps.platform_admin`)

#### 1.1 Description
Provides SaaS operators with central governance over tenant organizations, subscription tiering, platform metrics, and system-wide security auditing.

#### 1.2 Functional Capabilities
- **Tenant Lifecycle Management:** Provisioning, activation, suspension, and tier upgrading for hotel organizations (`STARTER`, `PROFESSIONAL`, `ENTERPRISE`).
- **Platform Analytics:** Real-time aggregation of active tenants, total managed properties, aggregate room count, monthly recurring revenue (MRR), and annual recurring revenue (ARR).
- **Cross-Tenant User Governance:** Search and inspection of platform-wide users, credential reset triggers, and account locking.
- **Cross-Tenant Audit Trail:** Centralized query engine for all tenant administrative actions with IP address, user-agent, and timestamp logging.

#### 1.3 Key API Endpoints
- `GET /api/v1/platform/stats/` — Real-time platform KPI metrics and revenue projections.
- `GET /api/v1/platform/tenants/` — List all registered tenant organizations.
- `POST /api/v1/platform/tenants/` — Provision a new tenant organization with admin credentials.
- `POST /api/v1/platform/tenants/{id}/suspend/` — Immediately revoke tenant access across all properties.
- `POST /api/v1/platform/tenants/{id}/activate/` — Restore a suspended tenant.
- `GET /api/v1/platform/audit-logs/` — Cross-tenant immutable audit records.

---

### Module 2: Authentication, Authorization & User Management (`apps.accounts`)

#### 2.1 Description
Handles secure multi-tenant identity verification, session persistence, role assignment, and Two-Factor Authentication.

#### 2.2 Functional Capabilities
- **Dual-Mode Login:** Validates credentials and returns JWT access/refresh tokens in both response body and HttpOnly Secure cookies.
- **Token Rotation & Refresh:** Seamless access token renewal using refresh tokens without forcing user logout.
- **Privileged 2FA Enforcement:** TOTP setup, verification, and enforcement for administrative roles.
- **User Directory:** Tenant-scoped user creation, role assignment, departmental grouping, and password lifecycle management.

#### 2.3 Key API Endpoints
- `POST /api/v1/auth/login/` — Authenticate user and issue tokens/cookies.
- `POST /api/v1/auth/refresh/` — Rotate access token.
- `POST /api/v1/auth/logout/` — Invalidate session and clear authentication cookies.
- `GET /api/v1/auth/me/` — Retrieve currently authenticated user profile and permissions.
- `POST /api/v1/auth/setup-2fa/` — Generate TOTP QR code/secret for privileged roles.
- `POST /api/v1/auth/verify-2fa/` — Validate 6-digit TOTP code and activate 2FA flag.
- `GET /api/v1/health/` & `GET /api/v1/ready/` — Kubernetes/load-balancer health probes.

---

### Module 3: Organization & Physical Property Hierarchy (`apps.properties` & `apps.organizations`)

#### 3.1 Description
Defines the spatial and organizational hierarchy of the enterprise: Organization → Regions → Property Groups → Properties → Buildings → Floors → Rooms.

#### 3.2 Functional Capabilities
- **Property Profile:** Configures hotel properties with address, timezone, base currency, tax identification, contact details, and check-in/out policies.
- **Spatial Subdivision:** Multi-building and multi-floor modeling to enable location-aware housekeeping and maintenance routing.
- **Amenity Catalog:** Master repository of property and room amenities (e.g., Ocean View, High-Speed WiFi, Mini-Bar, Balcony).

#### 3.3 Key API Endpoints
- `GET /api/v1/properties/` — List all properties within the tenant's organization.
- `POST /api/v1/properties/` — Create and configure a new property.
- `GET /api/v1/properties/{id}/buildings/` — List buildings belonging to a property.
- `GET /api/v1/properties/{id}/floors/` — List floors within buildings.

---

### Module 4: Room Classification & Inventory Management (`apps.rooms`)

#### 4.1 Description
Maintains room typologies, physical room units, cleanliness statuses, and rate plans.

#### 4.2 Functional Capabilities
- **Room Types:** Categorization by base occupancy, maximum occupancy, bed configurations, and base rate.
- **Room Registry:** Unique room number numbering, floor association, physical attributes, and operational status tracking:
  - Cleanliness Status: `CLEAN`, `DIRTY`, `INSPECTED`, `CLEANING_IN_PROGRESS`.
  - Occupancy Status: `VACANT`, `OCCUPIED`.
  - Service Status: `IN_SERVICE`, `OUT_OF_ORDER`, `OUT_OF_SERVICE`.
- **Rate Plans:** Configurable rate plans (e.g., Room Only, Bed & Breakfast, Non-Refundable, Corporate Negotiated) with cancellation policies.

#### 4.3 Key API Endpoints
- `GET /api/v1/rooms/room-types/` — List all room categories with pricing and capacities.
- `GET /api/v1/rooms/` — Query all physical rooms with status filters (`floor`, `status`, `cleanliness`).
- `POST /api/v1/rooms/` — Add a physical room unit.
- `PATCH /api/v1/rooms/{id}/status/` — Update room operational/cleanliness state.

---

### Module 5: Dynamic Pricing & Revenue Management (`apps.pricing`)

#### 5.1 Description
Automates rate yield management based on real-time occupancy thresholds, booking velocity pace, and market demand bands.

#### 5.2 Functional Capabilities
- **Demand Band Automation:** System categorizes dates into demand bands (`LOW`, `BASE`, `SURGE`, `SUPER_SURGE`).
- **Dynamic Multipliers:** Rules automatically apply price multipliers (e.g., +25% when property occupancy exceeds 85%).
- **Manual Yield Override:** Revenue managers can enforce date-range price overrides with audit trail tracking.

#### 5.3 Key API Endpoints
- `GET /api/v1/pricing/demand-bands/` — Current occupancy pace, active band, and recommended multiplier.
- `GET /api/v1/pricing/rules/` — View active automated dynamic pricing rules.
- `POST /api/v1/pricing/overrides/` — Apply manual rate override for specific room types and dates.

---

### Module 6: High-Performance Availability Engine (`apps.availability`)

#### 6.1 Description
Provides sub-50ms room availability search for online booking engines, OTAs, and front desk reservation agents.

#### 6.2 Functional Capabilities
- **Date-Range Inventory Calculation:** Computes total rooms minus confirmed/checked-in reservations minus out-of-order rooms for given dates.
- **Occupancy Validation:** Filters room types capable of accommodating requested adults and children.
- **Real-Time Price Calculation:** Combines active base rate, dynamic pricing rules, and length-of-stay multipliers.

#### 6.3 Key API Endpoints
- `GET /api/v1/availability/search/?property_id={uuid}&check_in=YYYY-MM-DD&check_out=YYYY-MM-DD&adults=2` — Returns available room types, available room counts, and total price breakdown.

---

### Module 7: Guest Profiles & CRM (`apps.guests`)

#### 7.1 Description
Stores unified guest profiles, identity documentation, contact details, stay history, and personalized preferences across all properties.

#### 7.2 Functional Capabilities
- **Identity & KYC:** Secure storage of passport/ID type, document number, issuing country, and signature images.
- **VIP & Preference Tracking:** VIP classification (`STANDARD`, `VIP`, `VVIP`), dietary requirements, pillow preferences, room proximity requests.
- **Stay History & Lifetime Metrics:** Automatic tracking of completed stays, total nights, and cumulative lifetime spend.

#### 7.3 Key API Endpoints
- `GET /api/v1/guests/` — Search guest profiles by name, email, phone, or passport number.
- `POST /api/v1/guests/` — Create or update guest profile record.
- `GET /api/v1/guests/{id}/history/` — View past reservations, folios, and service requests.

---

### Module 8: Central Reservation System (CRS) (`apps.reservations`)

#### 8.1 Description
Core booking engine orchestrating reservation creation, date modifications, cancellations, room allocations, and channel attribution.

#### 8.2 Functional Capabilities
- **Booking Creation:** Atomic transaction generating unique confirmation code (e.g., `RES-9812A4`), verifying room availability, creating guest profile if absent, and instantiating an empty master `Folio`.
- **Reservation States:** `PENDING`, `CONFIRMED`, `CHECKED_IN`, `CHECKED_OUT`, `CANCELLED`, `NO_SHOW`.
- **Channel Attribution:** Distinguishes booking origins (`DIRECT`, `WEBSITE`, `BOOKING_COM`, `EXPEDIA`, `CORPORATE`).
- **Idempotency Protection:** Enforces `idempotency_key` on reservation creation to eliminate double-booking upon network retries.

#### 8.3 Key API Endpoints
- `GET /api/v1/reservations/` — Filterable reservation list (`property`, `status`, `check_in_date`, `guest`).
- `POST /api/v1/reservations/` — Create new reservation with guest and room allocation data.
- `GET /api/v1/reservations/{id}/` — Retrieve detailed reservation payload including room and folio.
- `POST /api/v1/reservations/{id}/cancel/` — Cancel reservation in accordance with rate plan cancellation policies.

---

### Module 9: Front Desk & Reception Operations (`apps.frontoffice`)

#### 9.1 Description
Facilitates real-time front desk guest arrivals, key-card issuance, room transfers, and departures.

#### 9.2 Functional Capabilities
- **Guest Check-In:**
  - Verifies guest identity and captures digital signature.
  - Updates reservation state to `CHECKED_IN`.
  - Sets physical room state to `OCCUPIED`.
  - Creates an audit `StayLog` record with timestamp and agent ID.
  - Emits real-time `GUEST_CHECKED_IN` WebSocket event.
- **Guest Check-Out:**
  - Validates that associated master `Folio` balance is zero (`0.00`) or settled.
  - Updates reservation state to `CHECKED_OUT`.
  - Marks physical room state to `DIRTY` and triggers housekeeping turnover task.
  - Closes the stay record.
- **Room Transfer:** Allows mid-stay room changes with automatic room status synchronization and folio continuity.

#### 9.3 Key API Endpoints
- `POST /api/v1/frontoffice/check-in/` — Execute check-in, assign physical room, issue key count.
- `POST /api/v1/frontoffice/check-out/` — Finalize departure and update room cleanliness to dirty.
- `POST /api/v1/frontoffice/transfer-room/` — Transfer guest to a different physical room.
- `GET /api/v1/frontoffice/stay-logs/` — Audit history of all guest arrivals and departures.

---

### Module 10: Unified Folio & Multi-Source Billing (`apps.billing`)

#### 10.1 Description
A single master financial ledger per stay that records all room charges, taxes, outlet purchases, and ancillary fees with automated recalculation.

#### 10.2 Functional Capabilities
- **Automated Folio Life Cycle:** Auto-created upon reservation confirmation; auto-settled when payments equal posted charges.
- **Multi-Source Charge Events:** Supports unified charge posting from disparate operational outlets:
  - `ROOM_RATE` (Nightly accommodation + room taxes)
  - `POS_RESTAURANT` (Dining bills and beverages)
  - `ROOM_SERVICE` (In-room dining)
  - `SPA` (Wellness treatments)
  - `LAUNDRY` (Dry cleaning / pressing)
  - `MINIBAR` (In-room consumption)
  - `BANQUET` (Event venue rental & catering)
  - `DAMAGE` (Incidentals and damage fees)
- **Authoritative Balance Recalculation:** Atomic recalculation formula:
  $$\text{Balance} = \sum(\text{Posted Charges}) - \sum(\text{Settled Payments})$$
- **Invoice & GL Export:** Generation of itemized PDF invoices and structured CSV/JSON General Ledger exports for corporate accounting software.

#### 10.3 Key API Endpoints
- `GET /api/v1/folios/{id}/` — View master folio, line-item charges, and transaction breakdown.
- `POST /api/v1/folios/{id}/charges/` — Post a new charge event to the folio.
- `POST /api/v1/folios/{id}/charges/{charge_id}/void/` — Void or reverse an incorrect charge.
- `GET /api/v1/folios/{id}/invoice/` — Generate printable tax invoice.
- `GET /api/v1/finance/gl-export/` — Export General Ledger transactions by date range.

---

### Module 11: Payments & Settlement Processing (`apps.payments`)

#### 11.1 Description
Processes monetary transactions, credit card authorizations, cash settlements, and refunds with strict idempotency.

#### 11.2 Functional Capabilities
- **Payment Methods:** `CREDIT_CARD`, `DEBIT_CARD`, `CASH`, `BANK_TRANSFER`, `CRYPTO`, `CORPORATE_ACCOUNT`.
- **Payment Gateways:** Supports automated online gateways (Stripe, Adyen) and manual counter terminals (`MANUAL_CASH`, `MANUAL_POS`).
- **Refund Management:** Controlled refund issuance tied to specific payment transactions with documented refund reasons.
- **Split Payments:** Enables a folio balance to be split and settled across multiple cards or guests.

#### 11.3 Key API Endpoints
- `POST /api/v1/payments/` — Process payment transaction and credit target folio.
- `POST /api/v1/payments/{id}/refund/` — Issue full or partial refund against a prior payment.
- `GET /api/v1/payments/` — Query transaction history filtered by date, payment method, or guest.

---

### Module 12: Dining, Table Management & Restaurant POS (`apps.operations`)

#### 12.1 Description
Point-of-Sale system for hotel restaurants, bars, and lounges, supporting table management, digital menus, and room billing.

#### 12.2 Functional Capabilities
- **Table Registry & Floor Plan:** Table layout across sections (Terrace Dining, Main Dining Hall, Rooftop Bar) with status indicators (`available`, `occupied`, `reserved`, `billing`).
- **Interactive Menu:** Item master with pricing, category, station routing (`grill`, `pantry`, `pastry`, `bar`), and dietary tags.
- **Direct Room Charge:** Ability to verify in-house guest status by room number and post dining totals directly to the guest's folio without physical cash handling.

#### 12.3 Key API Endpoints
- `GET /api/v1/dining/tables/` — Real-time table occupancy status.
- `PATCH /api/v1/dining/tables/{id}/status/` — Update table state (`occupied`, `billing`, etc.).
- `GET /api/v1/dining/menu/` — Fetch active menu items categorized by department.
- `POST /api/v1/dining/orders/` — Create new table order.
- `POST /api/v1/dining/orders/{id}/post-to-room/` — Transfer order total to in-house guest folio.

---

### Module 13: Kitchen Order Tickets (KOT) & Kitchen Display System (KDS) (`apps.operations`)

#### 13.1 Description
Automates kitchen workflow by dispatching dining tickets to designated prep stations and updating wait staff in real time.

#### 13.2 Functional Capabilities
- **Ticket Routing:** Automatically distributes order items to grill, bar, pantry, or pastry display screens.
- **KOT Lifecycle:** `pending` → `preparing` → `ready` → `served` → `cancelled`.
- **WebSocket Broadcasts:** Emits `KOT_ORDER_FIRED` and `KOT_STATUS_CHANGED` to synchronize kitchen tablets and server handhelds instantly.

#### 13.3 Key API Endpoints
- `GET /api/v1/kot/orders/` — List active kitchen tickets grouped by prep station.
- `POST /api/v1/dining/orders/{id}/fire-kot/` — Fire order ticket to kitchen stations.
- `PATCH /api/v1/kot/orders/{id}/status/` — Transition ticket state (`preparing`, `ready`).
- `POST /api/v1/kot/orders/{id}/cancel/` — Void ticket with required cancellation reason.

---

### Module 14: Housekeeping & Room Status Management (`apps.operations`)

#### 14.1 Description
Coordinates cleaning staff schedules, room turnover prioritization, hygiene inspection checklists, and lost & found logging.

#### 14.2 Functional Capabilities
- **Automated Task Dispatch:** Automatically generates a `turnover` task when a guest checks out or a `stayover` daily clean for multi-night stays.
- **Task Types & Priorities:** Supports `turnover`, `daily_clean`, `deep_clean`, and `touch_up` with priorities (`high`, `medium`, `low`).
- **Digital Inspection Checklist:** Attendants check off individual sanitation tasks (e.g., linen strip, vanity sanitize, mini-bar restock) before submitting rooms for inspection.
- **Lost & Found Repository:** Catalog of discovered items with location found, finder details, photo URL, and claim release tracking.

#### 14.3 Key API Endpoints
- `GET /api/v1/housekeeping/tasks/` — Query active cleaning assignments by attendant or floor.
- `PATCH /api/v1/housekeeping/tasks/{id}/checklist/` — Check off individual cleaning items.
- `PATCH /api/v1/housekeeping/tasks/{id}/status/` — Update task status (`cleaning_started`, `completed`).
- `GET /api/v1/housekeeping/lost-and-found/` — View unclaimed/claimed lost items.
- `POST /api/v1/housekeeping/lost-and-found/` — Register newly found guest property.
- `POST /api/v1/housekeeping/lost-and-found/{id}/claim/` — Process verified return of lost item.

---

### Module 15: Facilities Maintenance & Engineering (`apps.operations`)

#### 15.1 Description
Work order tracking system for preventative maintenance, physical plant issues, and guest room repairs.

#### 15.2 Functional Capabilities
- **Ticket Logging:** Creation of maintenance tickets with severity levels (`CRITICAL`, `HIGH`, `NORMAL`, `LOW`) and category tagging (HVAC, Plumbing, Electrical, Carpentry).
- **Technician Assignment:** Workflow for allocating tickets to engineering technicians with start/completion timestamps.
- **Automatic Room Status Sync:** Critical room tickets automatically place the room into `OUT_OF_ORDER`, preventing the front desk or CRS from booking it.

#### 15.3 Key API Endpoints
- `GET /api/v1/maintenance/tickets/` — List work orders filtered by status (`open`, `in_progress`, `resolved`).
- `POST /api/v1/maintenance/tickets/` — Submit new maintenance request.
- `POST /api/v1/maintenance/tickets/{id}/assign/` — Assign work order to engineering technician.
- `PATCH /api/v1/maintenance/tickets/{id}/resolve/` — Mark repair complete and restore room to service.

---

### Module 16: Chauffeur, Fleet & Transport Logistics (`apps.operations`)

#### 16.1 Description
Manages luxury fleet vehicles, in-house chauffeurs, external transport vendors, and airport transfer dispatches.

#### 16.2 Functional Capabilities
- **Fleet Registry:** Vehicle details (make, model, license plate, seating capacity, maintenance status).
- **Chauffeur Directory:** Driver assignment, contact details, and license verification.
- **Trip Workflow:** `scheduled` → `assigned` → `in_transit` → `completed` → `cancelled`.
- **Third-Party Vendor Isolation:** Security rules ensure external transport vendors only access trips assigned directly to them.

#### 16.3 Key API Endpoints
- `GET /api/v1/transport/trips/` — Active and scheduled guest transfer trips.
- `POST /api/v1/transport/trips/` — Schedule a new guest transfer.
- `POST /api/v1/transport/trips/{id}/dispatch/` — Dispatch driver and mark trip in transit.
- `GET /api/v1/transport/vehicles/` — View vehicle fleet availability.
- `GET /api/v1/transport/drivers/` — View driver directory.

---

### Module 17: Concierge, Spa & Wellness (`apps.operations`)

#### 17.1 Description
Scheduling and appointment booking for spa treatments, massages, wellness consultations, and resort activities.

#### 17.2 Functional Capabilities
- **Service Catalog:** Treatments with duration, pricing, and required room/equipment facilities.
- **Therapist Scheduling:** Calendar availability per wellness therapist.
- **Folio Integration:** Automatically routes spa treatment charges and gratuities to the guest's hotel room folio.

#### 17.3 Key API Endpoints
- `GET /api/v1/spa/services/` — View available wellness treatments and prices.
- `GET /api/v1/spa/appointments/` — List scheduled appointments.
- `POST /api/v1/spa/appointments/` — Book appointment with therapist and guest details.

---

### Module 18: Security & Gate Access Control (`apps.operations`)

#### 18.1 Description
Perimeter security management, logging visitor vehicle entries, delivery trucks, guest passes, and employee badge scans.

#### 18.2 Functional Capabilities
- **Access Logging:** Vehicle license plates, visitor names, driver licenses, purpose of visit, and entry timestamps.
- **Exit Verification:** Records departure timestamps and flags visitors exceeding scheduled visiting duration.

#### 18.3 Key API Endpoints
- `GET /api/v1/security/logs/` — Access logs for the active property.
- `POST /api/v1/security/logs/` — Record vehicle/visitor entry.
- `POST /api/v1/security/logs/{id}/exit/` — Record verified visitor exit.

---

### Module 19: Inventory Control & Procurement (`apps.operations`)

#### 19.1 Description
Stock control for housekeeping linens, bathroom amenities, F&B ingredients, and maintenance hardware across property storehouses.

#### 19.2 Functional Capabilities
- **Stock Tracking:** Real-time stock counts, storage locations, unit costs, and par level alerts.
- **Automated Reordering:** Flags stock items below minimum threshold.
- **Purchase Order (PO) Lifecycle:** `draft` → `pending_approval` → `ordered` → `received` → `cancelled`.

#### 19.3 Key API Endpoints
- `GET /api/v1/inventory/stock/` — Current stock catalog and low-stock alerts.
- `POST /api/v1/inventory/purchase-orders/` — Create new purchase order for supplier.
- `POST /api/v1/inventory/purchase-orders/{id}/receive/` — Mark purchase order items received and auto-increment inventory counts.

---

### Module 20: Banquets, Conferences & Event Management (`apps.operations`)

#### 20.1 Description
Coordinates venue bookings, conference halls, weddings, AV equipment packages, and banquet catering menus.

#### 20.2 Functional Capabilities
- **Venue Master:** Capacities (theater, banquet, classroom), hourly/daily rates, square footage.
- **Event Scheduling:** Multi-day booking with setup and teardown buffer times.
- **Event Folio Routing:** Automatically compiles venue hire, catering, and equipment into an event master bill.

#### 20.3 Key API Endpoints
- `GET /api/v1/events/venues/` — List conference halls and banquet rooms.
- `GET /api/v1/events/` — Query scheduled corporate meetings and banquets.
- `POST /api/v1/events/` — Reserve event venue with catering package.
- `POST /api/v1/events/{id}/post-to-folio/` — Generate billing charges for event host.

---

### Module 21: Cloakroom & Luggage Tracking (`apps.operations`)

#### 21.1 Description
Secure baggage storage for early guest arrivals, post-checkout holding, and concierge luggage assistance.

#### 21.2 Functional Capabilities
- **Luggage Ticket Issuance:** Generates unique barcode/alphanumeric ticket (e.g., `CR-55401`), recording bag count, storage bay, and guest identity.
- **Secure Release:** Verifies claim ticket before authorizing baggage retrieval.

#### 21.3 Key API Endpoints
- `GET /api/v1/cloakroom/tickets/` — View currently checked luggage items.
- `POST /api/v1/cloakroom/tickets/` — Check in luggage pieces and issue ticket.
- `POST /api/v1/cloakroom/tickets/{id}/release/` — Record verified claim and release bags.

---

### Module 22: OTA Distribution & Channel Management (`apps.operations`)

#### 22.1 Description
Two-way synchronization between HMOS room inventory and external Online Travel Agencies (Booking.com, Expedia, Airbnb, Agoda).

#### 22.2 Functional Capabilities
- **ARI Push:** Pushes Availability, Rates, and Inventory (ARI) updates to external channels upon any booking or rate change.
- **Channel Mapping:** Maps internal room types to OTA rate codes.
- **Two-Way Booking Ingestion:** Ingests external OTA bookings into HMOS with channel commission calculations.

#### 22.3 Key API Endpoints
- `GET /api/v1/channels/` — Status of connected OTA channels.
- `POST /api/v1/channels/{channel_code}/sync/` — Force instant two-way inventory sync.
- `GET /api/v1/channels/mappings/` — View room-type to channel mapping rules.

---

### Module 23: Staff, Rostering & Human Resources (`apps.operations`)

#### 23.1 Description
Departmental employee records, contact info, shift allocations, and active duty status.

#### 23.2 Functional Capabilities
- **Employee Directory:** Tracks employee IDs, department (Front Desk, Housekeeping, Kitchen, Engineering), job title, and shift status.
- **Roster & Attendance:** Displays active on-duty personnel for manager dispatch.

#### 23.3 Key API Endpoints
- `GET /api/v1/hr/staff/` — Query staff directory with department and duty filters.
- `POST /api/v1/hr/staff/` — Register new employee profile.

---

### Module 24: Loyalty Program, Guest Reviews & Marketing (`apps.loyalty`)

#### 24.1 Description
Guest loyalty tiers, points accumulation, NPS sentiment analysis, and targeted promotional discount campaigns.

#### 24.2 Functional Capabilities
- **Loyalty Tiers:** Automatic qualification for `Silver`, `Gold`, and `Platinum` tiers based on completed stays or total spend.
- **Points Ledger:** Points earn on room spend and redemption for room upgrades or dining discounts.
- **Guest Feedback & NPS:** Customer satisfaction ratings (1-5 stars) and NPS calculation.
- **Promotional Campaigns:** Promo code engine supporting percentage or fixed discounts with date restrictions.

#### 24.3 Key API Endpoints
- `GET /api/v1/loyalty/tiers/` — Tier distribution metrics, average rating, and NPS score.
- `GET /api/v1/loyalty/members/` — Search loyalty members and point balances.
- `GET /api/v1/loyalty/reviews/` — View submitted guest reviews.
- `POST /api/v1/loyalty/reviews/` — Submit guest stay review.
- `GET /api/v1/loyalty/promos/` — View active marketing campaign codes.

---

### Module 25: Corporate Governance & Shareholder Portal (`apps.corporate`)

#### 25.1 Description
Multi-property corporate oversight, executive KPI aggregation, dividend tracking, and read-only investor reporting.

#### 25.2 Functional Capabilities
- **Executive Portfolios:** Grouping properties into Regions and Property Groups with executive management assignments.
- **Corporate KPI Dashboard:** Real-time calculation of portfolio RevPAR, ADR, Occupancy Rate, Total Revenue, and Net Profit Margins.
- **Shareholder Portal:** Restricted read-only view providing accredited shareholders with equity percentages, approved dividend distributions, and quarterly financial statements.

#### 25.3 Key API Endpoints
- `GET /api/v1/corporate/regions/` — View corporate geographic regions.
- `GET /api/v1/corporate/property-groups/` — View property groupings.
- `GET /api/v1/executive/kpi/` — Executive KPI summary (portfolio occupancy, ADR, RevPAR).
- `GET /api/v1/shareholder/portal/` — Shareholder equity summary and dividend payouts.
- `GET /api/v1/shareholder/reports/` — Download audited corporate financial reports.

---

### Module 26: Real-Time Event Bus & WebSockets (`apps.operations.consumers`)

#### 26.1 Description
Asynchronous bidirectional communication pipeline powered by Django Channels for zero-latency operations.

#### 26.2 Functional Capabilities
- **Channel Scoping:** Connections are scoped per tenant and property (`ws://127.0.0.1:8000/ws/`).
- **Standard Event Types:**
  - `KOT_ORDER_FIRED`: Dispatches newly placed restaurant orders to kitchen screens.
  - `KOT_STATUS_CHANGED`: Notifies wait staff when food is marked ready by chefs.
  - `ROOM_STATUS_CHANGED`: Informs front desk when housekeeping completes cleaning.
  - `GUEST_CHECKED_IN`: Triggers welcome sequences and arrival notifications.

---

## 5. Non-Functional Requirements (NFRs)

### 5.1 Performance & Latency
- **API Response Times:** Standard CRUD operations must respond in $\le 200\text{ ms}$ under nominal load.
- **Availability Search Engine:** Date-range room searches must execute in $\le 50\text{ ms}$ using indexed room-type matrices.
- **WebSocket Dispatch:** Operational events (KOT, room status) must deliver to connected terminals in $\le 100\text{ ms}$.

### 5.2 Scalability & Concurrency
- **Multi-Tenant Scalability:** The database layer must support hundreds of isolated tenant organizations in a shared-database configuration without table locking.
- **Idempotent Billing & Reservations:** Payment and booking creation must require client-provided UUID `idempotency_key` headers to prevent duplicate financial charges during network retries.

### 5.3 Security, Privacy & Compliance
- **Data Isolation:** All database queries must automatically include `organization_id` via `TenantScopedManager`. Zero cross-tenant data bleed is tolerated.
- **Authentication:** Passwords hashed with PBKDF2 with SHA-256; JWT tokens signed with HMAC-SHA256. Privileged accounts mandate 2FA.
- **PCI-DSS Compliance:** Cardholder data (PAN, CVV) is never stored in plain text. Integrations use tokenized payment gateways (Stripe Elements / Tokens).
- **OWASP Compliance:** Enforces CSRF tokens, strict CORS whitelist, input sanitization, and SQL injection prevention via Django ORM parameterization.

### 5.4 Auditability & Reliability
- **System Uptime:** Designed for $99.9\%$ operational availability.
- **Immutable Financial Records:** Charge events and payments cannot be physically deleted; corrections require explicit adjustment, void, or refund records.
- **Health Probes:** Active `/api/v1/health/` and `/api/v1/ready/` probes monitoring database connectivity, cache status, and disk availability.

---

## 6. Entity Relationship & Data Model Architecture

The following diagram illustrates the relationship between the core entities of HMOS:

```
┌────────────────────────────────────────────────────────┐
│                      Organization                      │
│                 (Multi-Tenant Scoping)                 │
└───────────┬────────────────────────────────┬───────────┘
            │ 1:N                            │ 1:N
            ▼                                ▼
┌───────────────────────┐        ┌───────────────────────┐
│       Property        │        │         User          │
└───────────┬───────────┘        │  (Role, 2FA, Email)   │
            │ 1:N                └───────────────────────┘
            ▼
┌───────────────────────┐
│       RoomType        │
└───────────┬───────────┘
            │ 1:N
            ▼
┌───────────────────────┐        ┌───────────────────────┐
│         Room          │        │     GuestProfile      │
│(Number, Cleanliness)  │        │(Name, VIP, KYC, Phone)│
└───────────┬───────────┘        └───────────┬───────────┘
            │                                │
            │ 1:N                            │ 1:N
            ▼                                ▼
┌────────────────────────────────────────────────────────┐
│                      Reservation                       │
│      (Dates, Adults, Status, Confirmation Code)        │
└───────────────────────────┬────────────────────────────┘
                            │ 1:1
                            ▼
┌────────────────────────────────────────────────────────┐
│                         Folio                          │
│     (Folio Number, Total Charges, Payments, Balance)   │
└─────────────┬────────────────────────────┬─────────────┘
              │ 1:N                        │ 1:N
              ▼                            ▼
┌───────────────────────────┐┌───────────────────────────┐
│        ChargeEvent        ││          Payment          │
│(Source, Amount, Tax, Pos) ││(Method, Gateway, Status)  │
└───────────────────────────┘└─────────────┬─────────────┘
                                           │ 1:N
                                           ▼
                             ┌───────────────────────────┐
                             │       PaymentRefund       │
                             └───────────────────────────┘
```

---

## 7. External Integrations & Interfaces

| Integration Category | Protocol | Description |
| :--- | :--- | :--- |
| **Payment Gateways** | REST / Webhook | Stripe, Adyen, and local banking gateways for secure card authorization and settlement. |
| **OTA Channels** | OTA OpenTravel XML / JSON | Real-time rate distribution and booking retrieval for Booking.com, Expedia, and Airbnb. |
| **Keycard Systems** | TCP/IP Socket / REST | Onity, Assa Abloy / VingCard encoder integration for RFID room key generation upon check-in. |
| **PBX / Telephony** | SIP / Serial | Call billing and automated wake-up call triggering. |
| **Accounting / ERP** | REST / CSV Export | Integration with SAP, Oracle Hospitality, QuickBooks, and Xero via automated General Ledger export. |

---

## 8. Document Approvals & Sign-Off

| Stakeholder Role | Name | Title | Date | Signature |
| :--- | :--- | :--- | :--- | :--- |
| **Principal Architect** | Lead System Architect | Architecture Review Board | 2026-10-20 | *Approved* |
| **Product Director** | Head of Hospitality Product | Global Product Strategy | 2026-10-20 | *Approved* |
| **Engineering Lead** | Backend Engineering Manager | Core Engineering Lead | 2026-10-20 | *Approved* |
| **QA / Security Lead** | Chief Information Security Officer| InfoSec & QA Compliance | 2026-10-20 | *Approved* |
