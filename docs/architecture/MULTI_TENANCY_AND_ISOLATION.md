# Multi-Tenancy and Property Isolation Architecture

**Document Status**: Segment 04 Deliverable  
**Platform**: OMNI HMOS Backend (Django 6.1.1 / DRF)

---

## 1. Organizational & Property Hierarchy

OMNI HMOS enforces strict hierarchical data boundaries across organizations, properties, physical infrastructure, and operational staff:

```text
SaaS Platform
└── Organization (Tenant)
    ├── Corporate Governance (Regions, PropertyGroups, ExecutiveAssignments, Shareholders)
    ├── Subscriptions & Platform Billing
    └── Properties
        ├── Buildings
        │   └── Floors
        │       └── Rooms / RoomTypes / RatePlans
        ├── Departments & Staff (User.assigned_properties)
        ├── Reservations & Availability
        ├── Front Office & StayLogs
        ├── Billing (Folios, ChargeEvents) & Payments
        └── Operations (Dining/KOT, Housekeeping, Maintenance, Transport, Spa, Inventory, Events)
```

---

## 2. Execution Context & Request Lifecycle

Tenant and property isolation relies on `contextvars.ContextVar` primitives in [common/context.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/context.py) (re-exported by [common/tenancy/context.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/tenancy/context.py)), ensuring async/ASGI and concurrent WSGI coroutine isolation:

- `_current_tenant` (`get_current_tenant` / `set_current_tenant` / `clear_current_tenant`)
- `_current_property` (`get_current_property` / `set_current_property` / `clear_current_property`)
- `_current_request_id` (`get_current_request_id` / `set_current_request_id` / `clear_current_request_id`)

### HTTP Request Lifecycle (`TenantContextMiddleware`)

Implemented in [common/tenancy/middleware.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/tenancy/middleware.py):

1. **Deterministic Reset**: Clears `_current_property` and `_current_tenant` at the start of `process_request`, as well as in `process_response` and `process_exception`.
2. **Restricted Public Exemptions**: Only unauthenticated public auth, health, schema, and public endpoints (`EXEMPT_PATHS` / `EXEMPT_PREFIXES`) skip tenant binding. Authenticated endpoints such as `/api/v1/auth/me/`, `/api/v1/auth/users/`, `/api/v1/auth/switch-tenant/`, and `/api/v1/auth/switch-property/` remain fully governed.
3. **Session & JWT User Resolution**: Inspects `request.user`; when unauthenticated via Django session, delegates to `CookieOrBearerJWTAuthentication` so Bearer JWT tokens and `access_token` cookies are verified *before* view dispatch.
4. **Validated Tenant Resolution (`X-Tenant-ID` / `omni_tenant_id`)**:
   - **Never trusts `X-Tenant-ID` unverified.**
   - **Regular users**: Cross-tenant `X-Tenant-ID` headers are rejected with HTTP `403`, and a `CROSS_TENANT_ACCESS_DENIED` audit event is emitted. Users without an active organization fail closed.
   - **Platform SuperAdmins (`is_superuser` or `role == 'SUPER_ADMIN'`)**: Fail closed when no active tenant is bound; cross-tenant access requires an explicit active `X-Tenant-ID` and emits a `SUPERADMIN_CROSS_TENANT_ACCESS` audit event.
5. **Validated Property Resolution (`X-Property-ID` / `omni_property_id`)**:
   - Resolves the requested property strictly within `organization=tenant` and `is_active=True`.
   - Validates `user_has_property_access(user, prop)`. Unauthorized or cross-organization properties return HTTP `403` and emit `CROSS_PROPERTY_ACCESS_DENIED`.

---

## 3. Authorization & Multi-Property Access Rules

Centralized in [common/tenancy/access.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/tenancy/access.py) alongside `User.assigned_properties` ([apps/accounts/models.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/accounts/models.py)):

| Role / Assignment | Organization Scope | Property Scope |
| :--- | :--- | :--- |
| `SUPER_ADMIN` / `is_superuser` | Active `X-Tenant-ID` (or own `user.organization`); otherwise none (fail closed) | All properties in active org, or single property if `X-Property-ID` is set |
| `ORG_ADMIN` | Active `user.organization` only | All properties in active org, or single property if `X-Property-ID` is set |
| Staff with non-empty `assigned_properties` | Active `user.organization` only | Strictly restricted to `assigned_properties ∩ active org` (single or multi-property), optionally narrowed by `X-Property-ID` |
| Legacy staff with empty `assigned_properties` | Active `user.organization` only | Organization-wide backward-compatible scope, narrowed by `X-Property-ID` if provided |

### ORM, Query, and Foreign-Key Invariants

- **`TenantScopedQuerySet.for_user(user)`** ([common/tenancy/models.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/tenancy/models.py)): Resolves the effective organization (`resolve_effective_organization(user)`) and automatically filters `organization=org`. If the model has a `property` foreign key, applies `get_authorized_property_ids(user, org)`.
- **`TenantScopedModel.save()`**: Auto-derives `organization` from `property.organization` or `_current_tenant`, and raises `ValidationError` if `property.organization_id != organization_id`.
- **`filter_queryset_by_property_scope()` & `validate_tenant_and_property_access()`**: Enforce organization and property authorization on non-`TenantScopedModel` resources (`Room`, `RoomType`, `Building`, `Floor`, `RatePlan`, `RoomRate`, `DynamicPricingRule`) and view mutations (`FrontOfficeViewSet`, `PaymentViewSet`, `ReservationViewSet`, `PropertyViewSet`, `CheckInWizardView`).
- **Serializer Validation**: `UserSerializer` prevents non-SuperAdmins from altering `organization`, escalating `role` to `SUPER_ADMIN`, or binding `assigned_properties` from another organization.

---

## 4. Non-HTTP Boundaries (Tasks, Cache, Storage, WebSockets, Exports)

| Subsystem | Module / Symbol | Isolation Guarantee |
| :--- | :--- | :--- |
| **Background Tasks** | `tenant_task_context`, `@tenant_task` ([common/tenancy/tasks.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/tenancy/tasks.py)) | Fails closed on missing/inactive `organization_id` or cross-tenant `property_id`; binds and clears `ContextVar`s in `finally`; emits `TENANT_TASK_EXECUTION` audit events. |
| **Caching** | `tenant_cache_key`, `tenant_cache_get/set/delete` ([common/tenancy/cache.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/tenancy/cache.py)) | Namespaces keys as `tenant:<org_id>:[prop:<prop_id>:]<key>`; raises `ValueError` if no tenant context is bound. |
| **File Storage** | `tenant_upload_path`, `assert_tenant_storage_path` ([common/storage/__init__.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/storage/__init__.py)) | Sanitizes filenames, stores under `tenants/<org_id>/properties/<prop_id>/...`, and blocks path traversal (`..`) or cross-tenant reads (`PermissionDenied`). |
| **WebSockets** | `HMOSGatewayConsumer` ([apps/operations/consumers.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/operations/consumers.py)) | Normalizes authorized property UUIDs to `str`, enforces `get_authorized_property_ids`, isolates `notifications_user_<id>` / `notifications_<org_id>`, and audits denied subscriptions (`WS_SUBSCRIPTION_DENIED`). |
| **Reports & Exports** | `CorporateKPIView`, `GLExportView`, `night_audit` | Aggregate strictly through `Property.objects.for_user`, `Folio.objects.for_user`, `Payment.objects.for_user`, and `ChargeEvent.objects.for_user`. |
