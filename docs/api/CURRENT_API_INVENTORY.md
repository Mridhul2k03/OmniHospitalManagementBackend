# OMNI HMOS — Current API Inventory

Generated directly from Django's `URLResolver` and `apps/operations/routing.py`.

---

## 1. Documentation, Admin & Health Probes

| Endpoint | Methods | View / Handler | Auth / Access |
| :--- | :--- | :--- | :--- |
| `/admin/` | GET, POST | Django Admin (Unfold) | Session Staff |
| `/api/schema/` | GET | `SpectacularAPIView` | OpenAPI 3.0 YAML/JSON |
| `/api/schema/swagger-ui/` | GET | `SpectacularSwaggerView` | Swagger UI |
| `/api/schema/redoc/` | GET | `SpectacularRedocView` | ReDoc UI |
| `/api/v1/health/` | GET | `HealthCheckView` | `AllowAny` |
| `/api/v1/ready/` | GET | `HealthCheckView` | `AllowAny` |

---

## 2. Authentication, OTP Registration & Tenants (`/api/v1/auth/` & `/api/v1/tenants/`)

| Endpoint | Methods | View / Handler | Access / Notes |
| :--- | :--- | :--- | :--- |
| `/api/v1/auth/login/` | POST | `CustomTokenObtainPairView` | `AllowAny` (JWT + HttpOnly cookies) |
| `/api/v1/auth/register/` | POST | `RegisterView` | `AllowAny` (Requires OTP verification) |
| `/api/v1/auth/register-institution/` | POST | `RegisterView` | Alias of `/register/` |
| `/api/v1/auth/register/send-otp/` | POST | `SendRegistrationOTPView` | `AllowAny` (`email` or `phone`) |
| `/api/v1/auth/register/verify-otp/` | POST | `VerifyRegistrationOTPView` | `AllowAny` (issues `verification_token`) |
| `/api/v1/auth/send-otp/` | POST | `SendRegistrationOTPView` | Alias of `/register/send-otp/` |
| `/api/v1/auth/verify-otp/` | POST | `VerifyRegistrationOTPView` | Alias of `/register/verify-otp/` |
| `/api/v1/auth/logout/` | POST | `LogoutView` | `AllowAny` (clears cookies) |
| `/api/v1/auth/refresh/` | POST | `TokenRefreshView` | `AllowAny` |
| `/api/v1/auth/me/` | GET | `CurrentUserView` | `IsAuthenticated` |
| `/api/v1/auth/change-password/` | POST | `ChangePasswordView` | `IsAuthenticated` |
| `/api/v1/auth/switch-tenant/` | POST | `SwitchTenantView` | `IsAuthenticated` |
| `/api/v1/auth/health/` & `/ready/` | GET | `HealthCheckView` | Duplicate of `/api/v1/health/` |
| `/api/v1/auth/users/` & `/{pk}/` | CRUD | `UserViewSet` | `IsOrganizationAdmin` |
| `/api/v1/auth/users/{pk}/reset-password/` | POST | `UserViewSet` | `IsOrganizationAdmin` |
| `/api/v1/auth/users/{pk}/toggle-active/` | POST | `UserViewSet` | `IsOrganizationAdmin` |
| `/api/v1/auth/users/{pk}/toggle-status/` | POST | `UserViewSet` | Alias of `toggle-active` |
| `/api/v1/auth/tenants/` & `/{pk}/` | GET | `TenantViewSet` | `IsAuthenticated` (`{pk}=current` supported) |
| `/api/v1/tenants/` & `/{pk}/` | GET | `TenantViewSet` | Duplicate mount of `/api/v1/auth/tenants/` |

---

## 3. Platform SuperAdmin & Organizations (`/api/v1/platform/` & `/api/v1/organizations/`)

| Endpoint | Methods | View / Handler | Access / Notes |
| :--- | :--- | :--- | :--- |
| `/api/v1/platform/stats/` | GET | `PlatformStatsView` | `IsPlatformSuperAdmin` (`is_superuser`) |
| `/api/v1/platform/audit-logs/` | GET | `PlatformAuditLogViewSet` | `IsPlatformSuperAdmin` |
| `/api/v1/platform/health/` & `/system/health/` | GET | `PlatformSystemHealthView` | `IsPlatformSuperAdmin` |
| `/api/v1/platform/tenants/` & `/{pk}/` | CRUD | `PlatformTenantViewSet` | `IsPlatformSuperAdmin` |
| `/api/v1/platform/tenants/{pk}/set-tier/` | POST | `PlatformTenantViewSet` | `IsPlatformSuperAdmin` |
| `/api/v1/platform/tenants/{pk}/toggle-status/` | POST | `PlatformTenantViewSet` | `IsPlatformSuperAdmin` |
| `/api/v1/platform/users/` & `/{pk}/` | CRUD | `PlatformUserViewSet` | `IsPlatformSuperAdmin` |
| `/api/v1/platform/users/{pk}/assign-tenant/` | POST | `PlatformUserViewSet` | `IsPlatformSuperAdmin` |
| `/api/v1/platform/users/{pk}/reset-password/` | POST | `PlatformUserViewSet` | `IsPlatformSuperAdmin` |
| `/api/v1/platform/users/{pk}/toggle-active/` | POST | `PlatformUserViewSet` | `IsPlatformSuperAdmin` |
| `/api/v1/organizations/` & `/{pk}/` | CRUD | `OrganizationViewSet` | `IsSuperAdmin` |
| `/api/v1/organizations/{pk}/set-tier/` | POST | `OrganizationViewSet` | `IsSuperAdmin` |
| `/api/v1/organizations/{pk}/toggle-status/` | POST | `OrganizationViewSet` | `IsSuperAdmin` |
| `/api/v1/organizations/switch-plan/` | POST | `OrganizationViewSet` | `IsAuthenticated` |

---

## 4. Corporate, Executive & Shareholder Portal

| Endpoint | Methods | View / Handler | Access / Notes |
| :--- | :--- | :--- | :--- |
| `/api/v1/corporate/regions/` & `/{pk}/` | CRUD | `RegionViewSet` | `IsOrganizationAdmin` |
| `/api/v1/corporate/property-groups/` & `/{pk}/` | CRUD | `PropertyGroupViewSet` | `IsOrganizationAdmin` |
| `/api/v1/corporate/executive-assignments/` & `/{pk}/` | CRUD | `ExecutiveAssignmentViewSet` | `IsOrganizationAdmin` |
| `/api/v1/corporate/kpis/` & `/api/v1/executive/kpis/` | GET | `CorporateKPIView` | `IsPropertyStaffOrAdmin`, `IsShareholderReadOnly` |
| `/api/v1/corporate/property-comparison/` & `/executive/...` | GET | `PropertyComparisonView` | Same |
| `/api/v1/corporate/occupancy-trend/` & `/executive/...` | GET | `OccupancyTrendView` | Same |
| `/api/v1/corporate/revenue-mix/` & `/executive/...` | GET | `RevenueMixView` | Same |
| `/api/v1/corporate/export-board-pack/` & `/executive/...` | GET | `ExportBoardPackView` | Same (PDF stream) |
| `/api/v1/shareholder/profile/` | GET | `ShareholderProfileView` | Same |
| `/api/v1/shareholder/assets/` | GET | `ShareholderAssetsView` | Same |
| `/api/v1/shareholder/dividends/` & `/{pk}/` | GET | `ShareholderDividendViewSet` | Same |
| `/api/v1/shareholder/dividends/{pk}/voucher-pdf/` | GET | `ShareholderDividendVoucherView` | Same (PDF stream) |
| `/api/v1/shareholder/reports/` & `/{pk}/` & `/financials/` | GET | `ShareholderReportViewSet` | Same |
| `/api/v1/shareholder/reports/{pk}/download/` & `/financials/{pk}/download/` | GET | `ShareholderFinancialDownloadView` | Same (PDF stream) |

---

## 5. Properties, Rooms, Availability, Guests, Reservations & Front Office

| Endpoint | Methods | View / Handler | Notes |
| :--- | :--- | :--- | :--- |
| `/api/v1/properties/` & `/{pk}/` | CRUD | `PropertyViewSet` | `IsPropertyStaffOrAdmin` |
| `/api/v1/properties/{pk}/buildings/` | GET | `PropertyViewSet` | Nested buildings |
| `/api/v1/properties/{pk}/policies/` | GET, PATCH, PUT | `PropertyViewSet` | Property check-in/out & contact |
| `/api/v1/buildings/` & `/{pk}/` & `/{pk}/floors/` | CRUD, GET | `BuildingViewSet` | `IsPropertyStaffOrAdmin` |
| `/api/v1/floors/` & `/{pk}/` | CRUD | `FloorViewSet` | `IsPropertyStaffOrAdmin` |
| `/api/v1/rooms/amenities/` & `/{pk}/` | CRUD | `RoomAmenityViewSet` | Global model (`RoomAmenity`) |
| `/api/v1/rooms/types/` & `/{pk}/` | CRUD | `RoomTypeViewSet` | `IsPropertyStaffOrAdmin` |
| `/api/v1/rooms/rooms/` & `/api/v1/rooms/` | CRUD | `RoomViewSet` | Mounted twice in `apps/rooms/urls.py` |
| `/api/v1/rooms/{pk}/status-transition/` (and `/rooms/rooms/...`) | POST | `RoomViewSet` | Room status state transition |
| `/api/v1/rooms/{pk}/transfer/` (and `/rooms/rooms/...`) | POST | `RoomViewSet` | Room transfer bridge |
| `/api/v1/rooms/rate-plans/` & `/rates/` | CRUD | `RatePlanViewSet`, `RoomRateViewSet` | `IsPropertyStaffOrAdmin` |
| `/api/v1/availability/search/` | GET | `AvailabilitySearchView` | `AllowAny` |
| `/api/v1/guests/` & `/{pk}/` | CRUD | `GuestProfileViewSet` | `IsPropertyStaffOrAdmin` |
| `/api/v1/reservations/` & `/{pk}/` | CRUD | `ReservationViewSet` | `IsPropertyStaffOrAdmin`, `IsShareholderReadOnly` |
| `/api/v1/reservations/today-arrivals/`, `/today-departures/`, `/in-house/` | GET | `ReservationViewSet` | Operational queues |
| `/api/v1/reservations/{pk}/cancel/`, `/check-in/`, `/check-out/` | POST | `ReservationViewSet` | Lifecycle transitions |
| `/api/v1/reservations/digital-check-in/`, `/{pk}/digital-check-in/`, `/{pk}/digital-checkin/` | POST | `ReservationViewSet` | Pre-arrival digital check-in |
| `/api/v1/reservations/wizard-submit/` | POST | `CheckInWizardView` | `AllowAny` self-service check-in |
| `/api/v1/frontoffice/stays/` & `/{pk}/` | GET | `StayLogViewSet` | `IsPropertyStaffOrAdmin`, `IsShareholderReadOnly` |
| `/api/v1/frontoffice/check-in/`, `/check-out/`, `/transfer-room/` | POST | `FrontOfficeViewSet` | Stay operations |

---

## 6. Billing, Payments, Pricing & Loyalty

| Endpoint | Methods | View / Handler | Notes |
| :--- | :--- | :--- | :--- |
| `/api/v1/billing/folios/` & `/api/v1/folios/` | CRUD | `FolioViewSet` | Dual mount (`billing/folios` & `folios`) |
| `/api/v1/billing/folios/{pk}/charges/` (and `/folios/...`) | POST | `FolioViewSet` | Idempotent `ChargeEvent` posting |
| `/api/v1/billing/folios/{pk}/void-charge/` & `/charges/{charge_id}/void/` | POST | `FolioViewSet` | Void with audit reason |
| `/api/v1/billing/folios/{pk}/payments/`, `/close/`, `/invoice-pdf/`, `/night-audit/` | POST, GET | `FolioViewSet` | Settlement, close, PDF, night audit |
| `/api/v1/billing/charge-events/` & `/{pk}/` | GET | `ChargeEventViewSet` | Read-only ledger events |
| `/api/v1/billing/gl-export/` & `/api/v1/finance/gl-export/` | GET | `GLExportView` | CSV General Ledger export |
| `/api/v1/payments/` & `/{pk}/` & `/{pk}/refund/` | CRUD, POST | `PaymentViewSet` | Record payments & process refunds |
| `/api/v1/pricing/` & `/api/v1/pricing/rules/` | CRUD | `DynamicPricingViewSet` | Dual router mount |
| `/api/v1/pricing/demand-bands/`, `/rules/`, `/overrides/`, `/{pk}/overrides/` | GET, POST, DELETE | `DynamicPricingViewSet` | `IsAuthenticated` |
| `/api/v1/loyalty/tiers/`, `/members/`, `/reviews/`, `/{pk}/respond/`, `/campaigns/` | GET, POST | `LoyaltyViewSet` | `IsAuthenticated` |

---

## 7. Operational Modules & WebSockets

| Prefix | Endpoints | View / Handler | Permission |
| :--- | :--- | :--- | :--- |
| `/api/v1/dining/` | `/tables/`, `/menu/`, `/menu-items/`, `/orders/`, `/orders/kot/`, `/orders/folio/`, `/orders/{order_id}/post-to-room/`, `/kot/*` | `DiningTablesView`, `MenuItemsView`, `DiningOrdersView`, `DiningOrderKOTView`, `DiningOrderFolioView`, `PostOrderToRoomView`, `KOTOrdersView`, `KOTOrderItemStatusView`, `CancelKOTOrderView` | `IsDiningStaff` |
| `/api/v1/kot/` | `/orders/`, `/orders/{pk}/`, `/orders/{pk}/status/`, `/orders/{pk}/items/{item_id}/status/`, `/orders/{pk}/cancel/`, `/events/` | `KOTOrdersView`, `KOTOrderItemStatusView`, `CancelKOTOrderView`, `KOTEventsReplayView` | `IsDiningStaff` |
| `/api/v1/housekeeping/` | `/tasks/`, `/tasks/{pk}/`, `/tasks/{pk}/checklist/`, `/lost-found/`, `/lost-found/{pk}/claim/` | `HousekeepingTasksView`, `HousekeepingChecklistView`, `LostAndFoundView`, `LostAndFoundClaimView` | `IsHousekeepingStaff` |
| `/api/v1/maintenance/` | `/tickets/`, `/tickets/{pk}/`, `/tickets/{pk}/assign/`, `/work-orders/`, `/work-orders/{pk}/` | `MaintenanceTicketsView`, `AssignTechnicianView` | `IsMaintenanceStaff` |
| `/api/v1/transport/` | `/trips/`, `/trips/{pk}/`, `/trips/{pk}/dispatch/`, `/vehicles/`, `/fleet/`, `/drivers/` | `TransportTripsView`, `DispatchTripView`, `TransportVehiclesView`, `TransportDriversView` | `IsTransportStaff` |
| `/api/v1/spa/` | `/services/`, `/appointments/`, `/appointments/{pk}/` | `SpaServicesView`, `SpaAppointmentsView` | `IsSpaStaff` |
| `/api/v1/security/` | `/gate-logs/`, `/gate-logs/{pk}/exit/`, `/cloakroom/`, `/cloakroom/{pk}/release/` | `SecurityGateLogsView`, `SecurityGateExitView`, `CloakroomTicketsView`, `CloakroomReleaseView` | `IsSecurityStaff` |
| `/api/v1/cloakroom/` | `/tickets/`, `/tickets/{pk}/release/` | `CloakroomTicketsView`, `CloakroomReleaseView` | `IsSecurityStaff` |
| `/api/v1/inventory/` | `/stock/`, `/stock/{pk}/`, `/po/` | `InventoryStockView`, `InventoryPurchaseOrderView` | `IsPropertyStaffOrAdmin` |
| `/api/v1/events/` | `/`, `/venues/`, `/{pk}/folio/` | `EventsView`, `EventsVenuesView`, `EventsFolioView` | `IsPropertyStaffOrAdmin` |
| `/api/v1/channels/` | `/`, `/sync/`, `/{pk}/`, `/{pk}/mappings/` | `ChannelsListView`, `ChannelsSyncView`, `ChannelMappingsView` | `IsPropertyStaffOrAdmin` |
| `/api/v1/hr/` | `/staff/`, `/staff/{pk}/` | `HRStaffView` | `IsPropertyStaffOrAdmin` |
| `ws://<host>/ws/` & `/ws/<channel_name>/` | WebSocket | `HMOSGatewayConsumer` | JWT query/header auth |
