# OMNI HMOS — Database Entity-Relationship Diagram (ERD)

**Database Engines**: PostgreSQL (Production) / SQLite (Local Development & Testing)  
**Primary Key Strategy**: UUID v4 across all 64 domain models.

---

## 1. Core Multi-Tenant & PMS Entity-Relationship Diagram

```mermaid
erDiagram
    ORGANIZATION ||--o{ USER : employs
    ORGANIZATION ||--o{ PROPERTY : owns
    ORGANIZATION ||--o{ GUEST_PROFILE : manages
    ORGANIZATION ||--o{ REGION : defines
    ORGANIZATION ||--o{ DYNAMIC_PRICING_RULE : configures
    ORGANIZATION ||--o{ LOYALTY_MEMBER : enrolls
    ORGANIZATION ||--o{ GUEST_REVIEW : receives
    ORGANIZATION ||--o{ PROMO_CAMPAIGN : runs
    ORGANIZATION ||--o{ OPERATIONAL_EVENT : emits

    REGION ||--o{ PROPERTY_GROUP : groups
    REGION ||--o{ PROPERTY : contains
    USER ||--o{ EXECUTIVE_ASSIGNMENT : holds
    USER ||--o| SHAREHOLDER_PROFILE : has
    SHAREHOLDER_PROFILE ||--o{ DIVIDEND_DISTRIBUTION : receives

    PROPERTY ||--o{ BUILDING : contains
    BUILDING ||--o{ FLOOR : has
    PROPERTY ||--o{ ROOM_TYPE : offers
    ROOM_TYPE }o--o{ ROOM_AMENITY : includes
    PROPERTY ||--o{ ROOM : houses
    FLOOR ||--o{ ROOM : locates
    ROOM_TYPE ||--o{ ROOM : categorizes
    ROOM_TYPE ||--o{ RATE_PLAN : prices
    RATE_PLAN ||--o{ ROOM_RATE : schedules
    PROPERTY ||--o{ ROOM_AVAILABILITY : tracks
    ROOM_TYPE ||--o{ ROOM_AVAILABILITY : inventories

    GUEST_PROFILE ||--o{ RESERVATION : books
    PROPERTY ||--o{ RESERVATION : hosts
    RESERVATION ||--o{ RESERVATION_ROOM : allocates
    ROOM_TYPE ||--o{ RESERVATION_ROOM : reserves
    ROOM ||--o{ RESERVATION_ROOM : assigns
    RESERVATION ||--o| STAY_LOG : tracks
    ROOM ||--o{ STAY_LOG : occupies

    RESERVATION ||--o| FOLIO : opens
    FOLIO ||--o{ CHARGE_EVENT : records
    FOLIO ||--o{ INVOICE : bills
    FOLIO ||--o{ PAYMENT : settles
    PAYMENT ||--o{ PAYMENT_REFUND : refunds

    DINING_SECTION ||--o{ DINING_TABLE : arranges
    DINING_TABLE ||--o{ DINING_ORDER : serves
    DINING_ORDER }o--o| FOLIO : posts_to
    MENU_CATEGORY ||--o{ MENU_ITEM : groups
    DINING_ORDER ||--o{ DINING_ORDER_ITEM : contains
    MENU_ITEM ||--o{ DINING_ORDER_ITEM : references
    KITCHEN_STATION ||--o{ KOT_TICKET : routes
    DINING_ORDER ||--o{ KOT_TICKET : fires
    KOT_TICKET ||--o{ KOT_ITEM : lists
    DINING_ORDER_ITEM ||--o| KOT_ITEM : dispatches

    ROOM ||--o{ HOUSEKEEPING_TASK : schedules
    HOUSEKEEPING_TASK_TYPE ||--o{ HOUSEKEEPING_TASK : defines
    ROOM ||--o{ LOST_AND_FOUND_ITEM : originates
    PROPERTY ||--o{ MAINTENANCE_TICKET : tracks
    ROOM ||--o{ MAINTENANCE_TICKET : affects
    MAINTENANCE_CATEGORY ||--o{ MAINTENANCE_TICKET : classifies
    MAINTENANCE_TICKET ||--o{ MAINTENANCE_LOG : audits

    TRANSPORT_VEHICLE ||--o{ DRIVER : assigned_to
    TRANSPORT_VEHICLE ||--o{ TRANSPORT_TRIP : serves
    DRIVER ||--o{ TRANSPORT_TRIP : drives
    STOCK_CATEGORY ||--o{ STOCK_ITEM : categorizes
    STOCK_ITEM ||--o{ STOCK_MOVEMENT : ledgers
    PURCHASE_ORDER ||--o{ PURCHASE_ORDER_ITEM : contains
    STOCK_ITEM ||--o{ PURCHASE_ORDER_ITEM : orders
    SPA_SERVICE ||--o{ SPA_APPOINTMENT : schedules
    BANQUET_VENUE ||--o{ BANQUET_EVENT : hosts
    OTA_CHANNEL ||--o{ CHANNEL_MAPPING : maps
```

---

## 2. Integrity Constraints, Indexes & Deletion Policies

### Unique Constraints & Idempotency Guards
- `Reservation`: `unique_together` replaced by conditional `UniqueConstraint(fields=['property', 'idempotency_key'], condition=Q(idempotency_key__gt=''))` (`unique_reservation_per_property_idempotency`), plus unique `confirmation_code`.
- `ChargeEvent`: `unique_together = ('property', 'idempotency_key')`, unique `event_id`.
- `Payment`: Conditional `UniqueConstraint(fields=['property', 'idempotency_key'], condition=Q(idempotency_key__gt=''))` (`unique_payment_per_property_idempotency`), unique `transaction_id`.
- `OperationalEvent`: `unique_together = [('organization', 'sequence_number')]`.
- `RoomAvailability`: `unique_together = ('property', 'room_type', 'date')`.
- `RegistrationOTP`: Unique `verification_token` UUID + composite index `['channel', 'target', 'purpose', '-created_at']`.

### Check Constraints (Segments 03–12)
- `Reservation`: `reservation_checkout_after_checkin` (`check_out_date > check_in_date`).
- `Payment`: `payment_amount_gt_zero` (`amount > 0`).
- `PaymentRefund`: `payment_refund_amount_gt_zero` (`amount > 0`).
- `DynamicPricingRule`: Non-negative modifier/percentage and priority constraints (`pricing.0002`).
- `LoyaltyMember`, `LoyaltyTransaction`, `GuestReview`, `PromoCampaign`: Points balance/delta, `1 <= rating <= 5`, and discount percentage constraints (`loyalty.0002`).

### Additional Schema Entities & Constraints (Segments 04–12)
- `accounts`: `User.token_version`, `User.assigned_properties` (M2M), `UserRoleAssignment` (scoped roles per organization/property/department, `accounts.0005`).
- `platform_admin`: `PlatformAuditLog` (`platform_admin.0001`).
- `organizations`: `OrganizationSubscription` plan, limits, trial/expiry dates (`organizations.0002`).
- `corporate`: `ShareholderProfile.authorized_properties` (M2M property perimeter, `corporate.0003`).
- `operations`: `OperationalEvent` transactional outbox fields (`event_id`, `organization`, `property`, `event_version`, `sequence_number`, `delivery_status`, `retry_count`, `operations.0009`).

### Composite Indexes
- `Reservation`: `['property', 'status', 'check_in_date']`
- `RoomAvailability`: `['property', 'room_type', 'date']`
- `Folio`: `['property', 'status']`
- `ChargeEvent`: `['folio', 'status']`
- `Payment`: `['property', 'status', 'created_at']`
- `OperationalEvent`: `['organization', 'channel', 'sequence_number']`

### Deletion Policies
- **Protected Historical/Financial Links (`on_delete=models.PROTECT`)**:
  - `Reservation.guest -> GuestProfile`
  - `ReservationRoom.room_type -> RoomType`
  - `Folio.guest -> GuestProfile`
  - `ChargeEvent.guest -> GuestProfile`
  - `Payment.guest -> GuestProfile`
  - `StayLog.guest -> GuestProfile`, `StayLog.room -> Room`
  - `DiningTable.section -> DiningSection`, `DiningOrder.table -> DiningTable`, `DiningOrderItem.menu_item -> MenuItem`, `KOTTicket.station -> KitchenStation`, `HousekeepingTask.task_type -> HousekeepingTaskType`, `MaintenanceTicket.category -> MaintenanceCategory`, `StockItem.category -> StockCategory`, `PurchaseOrderItem.stock_item -> StockItem`
- **Soft Deletion (`SoftDeletableModel`)**: All `TenantScopedModel` entities default to `objects.filter(is_active=True)` via `SoftDeletableManager` and expose `.soft_delete()` / `.restore()` to preserve audit trails.
