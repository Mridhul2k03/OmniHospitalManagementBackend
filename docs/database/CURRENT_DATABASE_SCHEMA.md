# OMNI HMOS — Current Database Schema

**Engine (Dev)**: SQLite (`db.sqlite3`)  
**Engine (Prod)**: PostgreSQL (`django.db.backends.postgresql` via `psycopg`)  
**Total Domain Models**: 64 models across 14 Django apps (`platform_admin` has 0 models).

---

## 1. Migration State Summary

All migrations in `accounts`, `admin`, `auth`, `availability`, `billing`, `contenttypes`, `corporate`, `frontoffice`, `guests`, `loyalty`, `operations`, `organizations`, `payments`, `pricing`, `properties`, `reservations`, `rooms`, and `sessions` are applied (`[X]`).

> **Pending Schema Drift Detected**:  
> `manage.py makemigrations --check --dry-run` reports 1 unmigrated constraint on `apps/reservations/models.py`:  
> `UniqueConstraint(fields=['property', 'idempotency_key'], name='unique_reservation_per_property_idempotency', condition=Q(idempotency_key__gt=''))`

---

## 2. Base Inheritance Patterns

| Pattern | Fields Provided | Apps / Models Using It |
| :--- | :--- | :--- |
| `TenantScopedModel` (`UUIDModel` + `TimeStampedModel` + `SoftDeletableModel`) | `id (UUID PK)`, `created_at`, `updated_at`, `is_active`, `organization (FK -> Organization)` | `Region`, `PropertyGroup`, `DividendDistribution`, `FinancialReport`, `Property`, `GuestProfile`, `Reservation`, `Folio`, `ChargeEvent`, `Invoice`, `Payment`, `PaymentRefund`, `StayLog`, and all 20 models in `operations`. |
| Custom / Non-`TenantScopedModel` | Varies (some omit `organization`, `created_at`, `updated_at`, or `is_active`) | `Organization`, `User`, `RegistrationOTP`, `ExecutiveAssignment` (no `is_active` inheritance conflict—defines own `is_active`), `ShareholderProfile`, `Building`, `Floor`, `RoomAmenity`, `RoomType`, `Room`, `RatePlan`, `RoomRate`, `RoomAvailability`, `ReservationRoom`, `DynamicPricingRule`, `LoyaltyMember`, `GuestReview`, `PromoCampaign`. |

---

## 3. Entity-Relationship Overview

```text
Organization (organizations_organization)
  |--< User (accounts_user)
  |--< Property (properties_property) [region -> corporate_region]
  |      |--< Building -> Floor
  |      |--< RoomType (M2M RoomAmenity) -> RatePlan -> RoomRate
  |      |--< Room (floor -> Floor, room_type -> RoomType)
  |      |--< RoomAvailability (property, room_type, date)
  |      |--< Reservation (guest -> GuestProfile)
  |      |      |--< ReservationRoom (room_type, allocated_room)
  |      |      |--1 StayLog (room -> Room)
  |      |      |--1 Folio
  |      |             |--< ChargeEvent
  |      |             |--< Invoice
  |      |             |--< Payment --< PaymentRefund
  |      |--< MaintenanceTicket, TransportTrip, StockItem, PurchaseOrder,
  |           SpaService, SpaAppointment, SecurityGateLog, CloakroomTicket,
  |           BanquetVenue, BanquetEvent, OTAChannel, StaffAttendance, OperationalEvent
  |--< GuestProfile
  |--< Region -> PropertyGroup
  |--< ExecutiveAssignment (user -> User, M2M Region)
  |--< ShareholderProfile (1:1 User) --< DividendDistribution
  |--< FinancialReport
  |--< DynamicPricingRule (room_type -> RoomType)
  |--< LoyaltyMember, GuestReview, PromoCampaign
  |--< DiningSection -> DiningTable -> DiningOrder -> DiningOrderItem --1 KOTItem
  |--< MenuCategory -> MenuItem -> DiningOrderItem
  |--< KitchenStation -> KOTTicket -> KOTItem

Standalone Auth Verification Table:
  RegistrationOTP (accounts_registrationotp)  [no FK; keyed by channel + target]
```

---

## 4. Complete Table & Model Inventory

### `apps.accounts`
1. **`User`** (`accounts_user`)
   - **PK**: `id` (`UUIDField`)
   - **Key Fields**: `email` (unique, indexed), `username` (unique, indexed), `first_name`, `last_name`, `role` (20 choices, indexed), `phone_number`, `is_email_verified`, `is_phone_verified`, `is_2fa_enabled`, `two_factor_secret`, `is_active` (indexed), `is_staff`, `is_superuser`, `date_joined`.
   - **FKs**: `organization -> organizations.Organization (CASCADE, nullable)`.
2. **`RegistrationOTP`** (`accounts_registrationotp`)
   - **PK**: `id` (`UUIDField`)
   - **Key Fields**: `channel` (`email`/`phone`), `target`, `purpose` (`register`), `otp_hash`, `attempts`, `max_attempts`, `is_verified`, `is_consumed`, `verification_token` (`UUIDField`, unique, nullable), `expires_at`, `verified_at`, `consumed_at`, `created_at`.
   - **Indexes**: `['channel', 'target', 'purpose', '-created_at']`.

### `apps.organizations`
3. **`Organization`** (`organizations_organization`)
   - **PK**: `id` (`UUIDField`)
   - **Fields**: `name` (unique), `code` (`SlugField`, unique), `legal_name`, `contact_email`, `contact_phone`, `address`, `subscription_tier` (`STARTER`/`PROFESSIONAL`/`ENTERPRISE`), `is_active` (indexed), `created_at` (indexed), `updated_at`.

### `apps.corporate`
4. **`Region`** (`corporate_region`) — `TenantScopedModel`; `unique_together: [('organization', 'code')]`.
5. **`PropertyGroup`** (`corporate_propertygroup`) — `TenantScopedModel`; `region -> Region (CASCADE)`; `unique_together: [('organization', 'code')]`.
6. **`ExecutiveAssignment`** (`corporate_executiveassignment`) — `TenantScopedModel`; `user -> User (CASCADE)`, `role`, `assigned_regions (M2M -> Region)`, `is_active`.
7. **`ShareholderProfile`** (`corporate_shareholderprofile`) — `TenantScopedModel`; `user (1:1 -> User, CASCADE)`, `ownership_units`, `ownership_percentage`, `investment_date`, `dividend_entitlement`, `notes`.
8. **`DividendDistribution`** (`corporate_dividenddistribution`) — `TenantScopedModel`; `shareholder -> ShareholderProfile (CASCADE)`, `period_label`, `amount`, `currency`, `status`, `disbursement_date`.
9. **`FinancialReport`** (`corporate_financialreport`) — `TenantScopedModel`; `title`, `report_type`, `period_label`, `publish_date`, `pdf_url`, `is_certified`.

### `apps.properties`
10. **`Property`** (`properties_property`) — `TenantScopedModel`; `region -> corporate.Region (SET_NULL, nullable)`, `name`, `code`, `property_type`, `address`, `city`, `state`, `country`, `postal_code`, `latitude`, `longitude`, `contact_email`, `contact_phone`, `currency`, `check_in_time`, `check_out_time`; `unique_together: [('organization', 'code')]`.
11. **`Building`** (`properties_building`) — `id (UUID)`, `property -> Property (CASCADE)`, `name`, `code`; `unique_together: [('property', 'code')]`.
12. **`Floor`** (`properties_floor`) — `id (UUID)`, `building -> Building (CASCADE)`, `floor_number`, `name`; `unique_together: [('building', 'floor_number')]`.

### `apps.rooms`
13. **`RoomAmenity`** (`rooms_roomamenity`) — `id (UUID)`, `name` (unique), `icon`, `description`.
14. **`RoomType`** (`rooms_roomtype`) — `id (UUID)`, `property -> Property (CASCADE)`, `name`, `code`, `base_occupancy`, `max_occupancy`, `base_price`, `description`, `amenities (M2M -> RoomAmenity)`, `is_active`; `unique_together: [('property', 'code')]`.
15. **`Room`** (`rooms_room`) — `id (UUID)`, `property -> Property (CASCADE)`, `room_type -> RoomType (CASCADE)`, `floor -> Floor (SET_NULL, nullable)`, `room_number` (indexed), `status` (indexed), `is_active`; `unique_together: [('property', 'room_number')]`.
16. **`RatePlan`** (`rooms_rateplan`) — `id (UUID)`, `property -> Property (CASCADE)`, `room_type -> RoomType (CASCADE)`, `name`, `code`, `meal_plan`, `cancellation_policy`, `is_active`; `unique_together: [('property', 'room_type', 'code')]`.
17. **`RoomRate`** (`rooms_roomrate`) — `id (UUID)`, `rate_plan -> RatePlan (CASCADE)`, `date` (indexed), `rate`; `unique_together: [('rate_plan', 'date')]`.

### `apps.availability`
18. **`RoomAvailability`** (`availability_roomavailability`) — `id (UUID)`, `property -> Property`, `room_type -> RoomType`, `date` (indexed), `total_rooms`, `available_rooms`, `locked_rooms`; `unique_together: [('property', 'room_type', 'date')]`; index on `['property', 'room_type', 'date']`.

### `apps.guests`
19. **`GuestProfile`** (`guests_guestprofile`) — `TenantScopedModel`; `user (1:1 -> User, SET_NULL, nullable)`, `first_name`, `last_name`, `email` (indexed), `phone_number`, `id_document_type`, `id_document_number`, `nationality`, `vip_status` (indexed), `preferences (JSON)`, `notes`.

### `apps.reservations`
20. **`Reservation`** (`reservations_reservation`) — `TenantScopedModel`; `property -> Property (CASCADE)`, `confirmation_code` (unique, indexed), `guest -> GuestProfile (PROTECT)`, `source`, `status` (indexed), `check_in_date` (indexed), `check_out_date` (indexed), `total_adults`, `total_children`, `total_amount`, `paid_amount`, `currency`, `special_requests`, `idempotency_key` (indexed); index `['property', 'status', 'check_in_date']`; pending constraint `unique_reservation_per_property_idempotency`.
21. **`ReservationRoom`** (`reservations_reservationroom`) — `id (UUID)`, `reservation -> Reservation (CASCADE)`, `room_type -> RoomType (PROTECT)`, `allocated_room -> Room (SET_NULL, nullable)`, `nightly_rate`.

### `apps.billing`
22. **`Folio`** (`billing_folio`) — `TenantScopedModel`; `property -> Property`, `reservation (1:1 -> Reservation)`, `guest -> GuestProfile (PROTECT)`, `folio_number` (unique, indexed), `status` (indexed), `total_charges`, `total_payments`, `balance`, `currency`.
23. **`ChargeEvent`** (`billing_chargeevent`) — `TenantScopedModel`; `event_id` (unique, indexed), `idempotency_key` (indexed), `property -> Property`, `folio -> Folio`, `reservation -> Reservation (SET_NULL, nullable)`, `room -> Room (SET_NULL, nullable)`, `guest -> GuestProfile (PROTECT)`, `source`, `outlet_code`, `description`, `amount`, `tax_amount`, `total_amount`, `status` (indexed), `posted_by -> User (SET_NULL, nullable)`; `unique_together: [('property', 'idempotency_key')]`; index `['folio', 'status']`.
24. **`Invoice`** (`billing_invoice`) — `TenantScopedModel`; `property -> Property`, `folio -> Folio`, `invoice_number` (unique, indexed), `issue_date`, `due_date`, `subtotal`, `tax`, `total`, `pdf_url`.

### `apps.payments`
25. **`Payment`** (`payments_payment`) — `TenantScopedModel`; `property -> Property`, `folio -> Folio`, `reservation -> Reservation (SET_NULL, nullable)`, `guest -> GuestProfile (PROTECT)`, `amount`, `currency`, `payment_method`, `gateway`, `status` (indexed), `transaction_id` (unique, indexed), `idempotency_key` (indexed), `gateway_payload (JSON)`, `paid_at`, `recorded_by -> User (SET_NULL, nullable)`.
26. **`PaymentRefund`** (`payments_paymentrefund`) — `TenantScopedModel`; `payment -> Payment (CASCADE)`, `amount`, `reason`, `status`, `refund_transaction_id` (unique), `processed_by -> User (SET_NULL, nullable)`.

### `apps.frontoffice`
27. **`StayLog`** (`frontoffice_staylog`) — `TenantScopedModel`; `property -> Property`, `reservation (1:1 -> Reservation)`, `guest -> GuestProfile (PROTECT)`, `room -> Room (PROTECT)`, `check_in_time`, `check_out_time`, `is_id_verified`, `signature_url`, `key_cards_issued`, `checked_in_by -> User (SET_NULL, nullable)`, `checked_out_by -> User (SET_NULL, nullable)`.

### `apps.operations` (20 models, all inheriting `TenantScopedModel`)
28. **`DiningSection`** (`operations_diningsection`) — `unique_together: [('organization', 'code')]`.
29. **`DiningTable`** (`operations_diningtable`) — `section -> DiningSection (PROTECT)`, `current_server -> User (SET_NULL)`; `unique_together: [('organization', 'table_number')]`; index `['section', 'status']`.
30. **`MenuCategory`** (`operations_menucategory`) — `unique_together: [('organization', 'code')]`.
31. **`MenuItem`** (`operations_menuitem`) — `category -> MenuCategory (PROTECT)`; `unique_together: [('organization', 'code')]`; indexes `['category', 'is_available']`, `['station', 'is_available']`.
32. **`DiningOrder`** (`operations_diningorder`) — `order_number` (unique), `table -> DiningTable (PROTECT)`, `server -> User`, `folio -> billing.Folio (SET_NULL)`; indexes `['table', 'status']`, `['server', 'status']`, `['folio']`.
33. **`DiningOrderItem`** (`operations_diningorderitem`) — `order -> DiningOrder (CASCADE)`, `menu_item -> MenuItem (PROTECT)`, `kot_ticket -> KOTTicket (SET_NULL)`, `prepared_by -> User`.
34. **`KitchenStation`** (`operations_kitchenstation`) — `unique_together: [('organization', 'code')]`.
35. **`KOTTicket`** (`operations_kotticket`) — `ticket_number` (unique), `order -> DiningOrder (CASCADE)`, `station -> KitchenStation (PROTECT)`, `acknowledged_by`, `completed_by`; indexes `['station', 'status']`, `['order', 'station']`.
36. **`KOTItem`** (`operations_kotitem`) — `kot_ticket -> KOTTicket (CASCADE)`, `order_item (1:1 -> DiningOrderItem, CASCADE)`, `prepared_by`.
37. **`HousekeepingTaskType`** (`operations_housekeepingtasktype`) — `unique_together: [('organization', 'code')]`.
38. **`HousekeepingTask`** (`operations_housekeepingtask`) — `room -> rooms.Room (CASCADE)`, `task_type -> HousekeepingTaskType (PROTECT)`, `assigned_to`, `inspected_by`; indexes `['room', 'status']`, `['assigned_to', 'status']`, `['status', 'priority']`.
39. **`LostAndFoundItem`** (`operations_lostandfounditem`) — `item_id` (unique), `room -> rooms.Room (SET_NULL)`, `found_by`, `claimed_by`, `verified_by`; indexes `['status', 'category']`, `['room', 'status']`.
40. **`MaintenanceCategory`** (`operations_maintenancecategory`) — `unique_together: [('organization', 'code')]`.
41. **`MaintenanceTicket`** (`operations_maintenanceticket`) — `ticket_number` (unique), `property -> properties.Property (CASCADE)`, `room -> rooms.Room (SET_NULL)`, `category -> MaintenanceCategory (PROTECT)`, `reported_by`, `assigned_to`; indexes `['property', 'status']`, `['room', 'status']`, `['assigned_to', 'status']`, `['priority', 'status']`.
42. **`MaintenanceLog`** (`operations_maintenancelog`) — `ticket -> MaintenanceTicket (CASCADE)`, `user -> User`.
43. **`TransportVehicle`** (`operations_transportvehicle`) — `license_plate` (unique); `unique_together: [('organization', 'license_plate')]`.
44. **`Driver`** (`operations_driver`) — `employee (1:1 -> User, CASCADE)`, `license_number` (unique), `assigned_vehicle -> TransportVehicle (SET_NULL)`.
45. **`TransportTrip`** (`operations_transporttrip`) — `trip_number` (unique), `property -> Property`, `guest -> GuestProfile (SET_NULL)`, `vehicle -> TransportVehicle (SET_NULL)`, `driver -> Driver (SET_NULL)`; indexes `['property', 'status']`, `['driver', 'status']`, `['vehicle', 'status']`, `['pickup_time', 'status']`.
46. **`StockCategory`** (`operations_stockcategory`) — `unique_together: [('organization', 'code')]`.
47. **`StockItem`** (`operations_stockitem`) — `property -> Property (CASCADE, nullable)`, `category -> StockCategory (PROTECT)`; `unique_together: [('organization', 'sku')]`; indexes `['property', 'status']`, `['category', 'status']`.
48. **`StockMovement`** (`operations_stockmovement`) — `stock_item -> StockItem (CASCADE)`, `performed_by -> User`; index `['stock_item', 'movement_type']`.
49. **`PurchaseOrder`** (`operations_purchaseorder`) — `po_number` (unique), `property -> Property (CASCADE, nullable)`, `ordered_by -> User`; index `['property', 'status']`.
50. **`PurchaseOrderItem`** (`operations_purchaseorderitem`) — `purchase_order -> PurchaseOrder (CASCADE)`, `stock_item -> StockItem (PROTECT)`.
51. **`SpaService`** (`operations_spaservice`) — `property -> Property (CASCADE, nullable)`.
52. **`SpaAppointment`** (`operations_spaappointment`) — `property -> Property (CASCADE, nullable)`, `service -> SpaService (SET_NULL, nullable)`. *(Note: `scheduled_datetime` is `CharField`).*
53. **`SecurityGateLog`** (`operations_securitygatelog`) — `property -> Property (CASCADE, nullable)`. *(Note: `entry_time`, `exit_time` are `CharField`).*
54. **`CloakroomTicket`** (`operations_cloakroomticket`) — `ticket_number` (unique), `property -> Property (CASCADE, nullable)`.
55. **`BanquetVenue`** (`operations_banquetvenue`) — `property -> Property (CASCADE, nullable)`.
56. **`BanquetEvent`** (`operations_banquetevent`) — `property -> Property (CASCADE, nullable)`, `venue -> BanquetVenue (SET_NULL, nullable)`. *(Note: `start_date`, `end_date` are `CharField`).*
57. **`OTAChannel`** (`operations_otachannel`) — `property -> Property (CASCADE, nullable)`. *(Note: `last_sync_at` is `CharField`).*
58. **`ChannelMapping`** (`operations_channelmapping`) — `channel -> OTAChannel (CASCADE)`.
59. **`StaffAttendance`** (`operations_staffattendance`) — `property -> Property (CASCADE, nullable)`, `user -> User (SET_NULL, nullable)`. *(Note: `clock_in_time` is `CharField`).*
60. **`OperationalEvent`** (`operations_operationalevent`) — `property -> Property (CASCADE, nullable)`, `sequence_number`, `channel`, `event_type`, `payload (JSON)`; `unique_together: [('organization', 'sequence_number')]`; index `['organization', 'channel', 'sequence_number']`.

### `apps.pricing`
61. **`DynamicPricingRule`** (`pricing_dynamicpricingrule`) — `id (UUID)`, `organization -> Organization (CASCADE)`, `room_type -> rooms.RoomType (CASCADE)`, `demand_band`, `surge_multiplier`, `is_manual_override`, `manual_override_rate`, `override_reason`, `created_at`, `updated_at`.

### `apps.loyalty`
62. **`LoyaltyMember`** (`loyalty_loyaltymember`) — `id (UUID)`, `organization -> Organization (CASCADE)`, `guest_name`, `guest_email`, `tier`, `points`, `stays_count`, `lifetime_spend`, `created_at`, `updated_at`.
63. **`GuestReview`** (`loyalty_guestreview`) — `id (UUID)`, `organization -> Organization (CASCADE)`, `reviewer_name`, `rating`, `stay_reference`, `feedback`, `review_date`, `status`, `management_response`, `created_at`.
64. **`PromoCampaign`** (`loyalty_promocampaign`) — `id (UUID)`, `organization -> Organization (CASCADE)`, `campaign_name`, `promo_code`, `discount_percentage`, `is_active`, `created_at`.

*(Total: 64 concrete model classes across 14 domain apps — `accounts`: 2, `organizations`: 1, `corporate`: 6, `properties`: 3, `rooms`: 5, `availability`: 1, `guests`: 1, `reservations`: 2, `billing`: 3, `payments`: 2, `frontoffice`: 1, `operations`: 33, `pricing`: 1, `loyalty`: 3.)*
