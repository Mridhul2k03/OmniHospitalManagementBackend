# SaaS Platform Administration & Subscription Entitlement Architecture

**Document Status**: Segment 07 Deliverable  
**Domains**: `apps.platform_admin` & `apps.organizations`

---

## 1. Tenant Onboarding & Provisioning Flow

Platform SuperAdmins provision tenants atomically via `POST /api/v1/platform/tenants/` ([apps/platform_admin/serializers.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/platform_admin/serializers.py)), bootstrapping organization metadata, subscription lifecycle, initial primary property, and initial `ORG_ADMIN` account in a single database transaction:

```mermaid
sequenceDiagram
    autonumber
    participant SA as Platform SuperAdmin
    participant API as PlatformTenantViewSet
    participant SubSvc as SubscriptionService
    participant DB as Postgres / SQLite
    participant Audit as PlatformAuditLog

    SA->>API: POST /api/v1/platform/tenants/ (org, tier, property, admin, trial_days)
    API->>DB: Validate slug uniqueness + Django password complexity
    API->>DB: Create Organization record
    API->>SubSvc: ensure_subscription(org, trial_days, billing_cycle, contracted_monthly_amount)
    SubSvc->>DB: Bind OrganizationSubscription + matching SubscriptionPlan
    API->>DB: Auto-bootstrap initial primary Property
    API->>DB: Create initial ORG_ADMIN User (is_staff=True)
    API->>Audit: emit_audit_event(TENANT_PROVISIONED)
    API-->>SA: 201 Created (Organization + entitlements + counts)
```

---

## 2. Subscription Lifecycle & Safe Suspension Recovery

Each `Organization` pairs 1:1 with an `OrganizationSubscription` (`TRIAL`, `ACTIVE`, `PAST_DUE`, `SUSPENDED`, `CANCELLED`, `EXPIRED`) governed by [apps/organizations/services.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/organizations/services.py).

```mermaid
stateDiagram-v2
    [*] --> TRIAL: Provision with trial_days
    [*] --> ACTIVE: Provision directly / Plan upgrade
    TRIAL --> ACTIVE: Payment / switch-plan upgrade
    TRIAL --> EXPIRED: now > trial_ends_at
    ACTIVE --> PAST_DUE: Billing grace window
    ACTIVE --> SUSPENDED: Platform suspension
    PAST_DUE --> SUSPENDED: Non-payment suspension
    ACTIVE --> CANCELLED: Cancellation
    SUSPENDED --> ACTIVE: SuperAdmin reactivation OR ORG_ADMIN switch-plan recovery
    EXPIRED --> ACTIVE: SuperAdmin extension OR ORG_ADMIN switch-plan recovery
```

### Access Control & Safe Exceptions (`TenantContextMiddleware` & `evaluate_policy`)

1. **Blocked When Inaccessible**: Non-SuperAdmin requests to operational endpoints fail closed with HTTP `403` (`SUBSCRIPTION_INACTIVE`) if `Organization.is_active=False`, status is `SUSPENDED`/`CANCELLED`/`EXPIRED`, `expires_at` has passed, or `TRIAL` has passed `trial_ends_at`. Every blocked attempt emits `SUSPENDED_TENANT_ACCESS_BLOCKED`.
2. **Recovery Safe Exceptions**: An `ORG_ADMIN` belonging to a suspended or expired organization is explicitly permitted to access `/api/v1/auth/me/`, `/api/v1/auth/permissions/`, `/api/v1/auth/logout/`, `/api/v1/auth/refresh/`, `/api/v1/organizations/subscription/`, and `/api/v1/organizations/switch-plan/` to inspect billing status or upgrade/recover their plan.
3. **Platform Administration Exception**: `SUPER_ADMIN` (`is_superuser`) requests under `/api/v1/platform/*` or `/api/v1/organizations/*` bypass tenant suspension locks so administrators can inspect metrics, adjust limits, record invoices, and toggle tenant status.

---

## 3. Configurable Feature Entitlements & Authoritative Revenue Metrics

Commercial prices and resource caps are **never hardcoded** in application code; plans and limits are stored in DB tables managed through `/api/v1/platform/plans/` and `/api/v1/platform/billing-records/`:

- **`SubscriptionPlan`** (`STARTER`, `PROFESSIONAL`, `ENTERPRISE`): Configures `monthly_price`, `annual_price`, `currency`, `enabled_modules`, `max_properties`, `max_users`, `max_rooms`, and `feature_flags`. When a limit field is `null`, no cap is imposed unless configured.
- **Upgrade / Downgrade Validation (`SubscriptionService.change_plan`)**: Before applying a downgrade, checks actual active property and user counts against the target plan's configured `max_properties` / `max_users`, rejecting over-quota downgrades cleanly (`400 Bad Request`).
- **Limit & Module Enforcement**:
  - `SubscriptionEntitlementService.is_module_enabled()` enforces plan modules inside `common.permissions.policy.evaluate_policy()` and hydrates `apps.accounts.capabilities`.
  - `assert_can_create_property()`, `assert_can_create_user()`, and `assert_can_create_room()` enforce active resource caps on `PropertyViewSet`, `UserViewSet`, `PlatformUserViewSet`, and `RoomViewSet`.
- **Real MRR & ARR Metrics (`compute_platform_revenue_metrics`)**:
  - `mrr` sums active non-trial `contracted_monthly_amount` (or configured `SubscriptionPlan.monthly_price` / `annual_price ÷ 12`). Unconfigured/free tenants contribute `$0.00` honestly.
  - `arr` equals `mrr × 12`.
  - `recognized_subscription_revenue` sums `SubscriptionBillingRecord` rows with `status='PAID'`.
