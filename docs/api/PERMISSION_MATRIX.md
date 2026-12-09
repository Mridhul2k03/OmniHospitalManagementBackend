# OMNI HMOS — Enterprise RBAC Permission Matrix

**Document Status**: Segment 06 Deliverable  
**Policy Engine**: [common/permissions/policy.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/permissions/policy.py)  
**DRF Integration**: [common/permissions/base.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/common/permissions/base.py)  
**Frontend Hydration Contract**: [apps/accounts/capabilities.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/accounts/capabilities.py) (`/api/v1/auth/login/`, `/api/v1/auth/me/`, `/api/v1/auth/permissions/`)

---

## 1. Architecture & Scoped Role Evaluation Plan

OMNI HMOS implements a **centralized, default-deny RBAC policy engine** spanning 6 scopes across all **20 preserved platform roles**:

1. **Platform Scope (`platform`)**: SaaS infrastructure control plane (`/api/v1/platform/*`, global room amenities). Strictly `SUPER_ADMIN` / `is_superuser`.
2. **Organization Scope (`organization`)**: Tenant settings, user/role administration, corporate KPIs, shareholder governance, and loyalty programs.
3. **Property Scope (`property`)**: Physical buildings, floors, rooms, rate plans, reservations, front office, billing, payments, pricing, and channels (`assigned_properties` + `X-Property-ID`).
4. **Department Scope (`department`)**: Operational sub-domains (`dining`, `housekeeping`, `maintenance`, `security`, `transport`, `spa`, `inventory`, `events`, `hr`).
5. **Resource & Action Scopes**: Fine-grained read vs write separation plus dedicated action overrides (e.g., `billing:void_charge`, `payments:refund`, `rooms:transfer`).
6. **Self Scope (`self`)**: Authenticated `GUEST` portal access restricted strictly to records owned by the logged-in guest's email/identity within their organization.

### Single-Role Assessment & Safe Scoped Role Migration Plan

- **Assessment**: A single global `User.role` column cleanly supports single-function staff (`FRONT_DESK`, `HOUSEKEEPING`, `ACCOUNTANT`) across zero, one, or multiple `assigned_properties`, **but cannot express distinct roles across multiple properties or multiple departments** (for example, `PROPERTY_MANAGER` at Property A and `ACCOUNTANT` at Property B).
- **Backward-Compatible Additive Solution (`UserRoleAssignment`)**:
  - [apps/accounts/models.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/accounts/models.py) adds `UserRoleAssignment(user, organization, property=None, department='', role, is_active)` via additive migration `accounts.0005_userroleassignment`.
  - **Zero Breaking Changes**: `User.role` and all 20 `ROLE_CHOICES` remain intact; existing users continue working identically without mandatory backfill.
  - **Safe Phased Adoption**:
    1. *Phase 1 (Current)*: Backend evaluates `effective_roles = {User.role} ∪ active UserRoleAssignment rows` scoped by organization, property, and department.
    2. *Phase 2*: Organization admins assign additive `UserRoleAssignment` entries via `/api/v1/auth/role-assignments/` for dual-role or multi-property supervisors.
    3. *Phase 3 (Optional Future)*: Backfill default `UserRoleAssignment` rows before deprecating coarse global role overrides—preserving `User.role` as primary display title.

---

## 2. Resource × Role Matrix

**Legend**: `ALL` = Full Read/Write/Action access (within tenant/property scope) · `RW` = Read & Write · `R` = Read-Only · `-` = Denied (`403 Forbidden`)

| Resource (Scope / Dept) | `SUPER_ADMIN` | `ORG_ADMIN` | `CEO` / `PRES` / `VP` | `OPS_DIR` | `PROP_MGR` | `FRONT_DESK` | `ACCOUNTANT` | `HOUSEKEEPING` | `MAINT` | `REST_POS` | `CHEF` | `SECURITY` | `DISP` | `DRIVER` | `VENDOR` | `HR` | `SHAREHOLDER` | `GUEST` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `platform` *(platform)* | **ALL** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` |
| `organizations` *(org)* | **ALL** | **RW** | `R` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` |
| `users` *(org / hr)* | **ALL** | **RW** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` |
| `properties` *(property)* | **ALL** | **RW** | `R` | **RW** | **RW** | `R` | `R` | `R` | `R` | `-` | `-` | `R` | `R` | `-` | `-` | `R` | `R` | `-` |
| `rooms` *(property)* | **ALL** | **ALL** | `R` | **ALL** | **ALL** | `RW`* | `R` | `RW`* | `R`** | `R` | `R` | `R` | `R` | `R` | `-` | `R` | `R` | `-` |
| `reservations` *(property)* | **ALL** | **RW** | `R` | **RW** | **RW** | **RW** | `R` | `R` | `R` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `frontoffice` *(property)* | **ALL** | **RW** | `R` | **RW** | **RW** | **RW** | `R` | `R` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `guests` *(property PII)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `R` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` |
| `billing` *(property)* | **ALL** | **ALL** | `R` | **ALL** | **ALL** | `RW`† | **ALL** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `payments` *(property)* | **ALL** | **ALL** | `R` | **ALL** | **ALL** | `RW`‡ | **ALL** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `pricing` *(property)* | **ALL** | **RW** | **RW** | **RW** | **RW** | `R` | `R` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `loyalty` *(org)* | **ALL** | **RW** | `R` | **RW** | **RW** | **RW** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `corporate` *(org)* | **ALL** | **RW** | **RW** (`VP`: `R`) | **RW** | `R` | `-` | `R` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `shareholder` *(org)* | **ALL** | **RW** | `R` | `R` | `-` | `-` | `R` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `dining` / `kot` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `-` | `-` | `-` | **RW** | **RW** | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `housekeeping` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `-` | **RW** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `maintenance` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `-` | `-` | **RW** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `security` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `-` | `-` | `-` | `-` | `-` | **RW** | `-` | `-` | `-` | `-` | `R` | `-` |
| `cloakroom` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `-` | `-` | `-` | `-` | `-` | **RW** | `-` | `-` | `-` | `-` | `R` | `-` |
| `transport` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `-` | `-` | `-` | `-` | `-` | `-` | **RW*** | **RW** | `R` | `-` | `R` | `-` |
| `spa` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `inventory` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | `-` | **RW** | `R`/consume | `R`/consume | `R`/consume | `R`/consume | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `events` *(dept)* | **ALL** | **RW** | `-` | **RW** | **RW** | **RW** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `channels` *(property)* | **ALL** | **RW** | `-` | **RW** | **RW** | `R` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `R` | `-` |
| `hr` *(dept)* | **ALL** | **ALL** | `R` (report) | **ALL** | **ALL** | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | **ALL** | `R` (masked PII, no report) | `-` |
| `guest_self` *(self)* | **ALL** | **RW** | `R` | `R` | **RW** | **RW** | `R` | `R` | `R` | `R` | `R` | `R` | `R` | `R` | `R` | `R` | `R` | **RW (Own Only)** |

> **Action-Level Notes**:
> - `*` `rooms:transfer` restricted to `SUPER_ADMIN`, `ORG_ADMIN`, `OPERATIONS_DIRECTOR`, `PROPERTY_MANAGER`, `FRONT_DESK`. `HOUSEKEEPING` may invoke `status_transition` and inspect rooms, not room transfers.
> - `**` `MAINTENANCE` may invoke `rooms:status_transition` (e.g., mark room Out-Of-Order / Ready).
> - `†` `billing:void_charge` / `void_charge_nested` restricted to `SUPER_ADMIN`, `ORG_ADMIN`, `OPERATIONS_DIRECTOR`, `PROPERTY_MANAGER`, and `ACCOUNTANT` (`FRONT_DESK` can post charges & run `night_audit`, not void posted ledger charges).
> - `‡` `payments:refund` restricted to `SUPER_ADMIN`, `ORG_ADMIN`, `OPERATIONS_DIRECTOR`, `PROPERTY_MANAGER`, and `ACCOUNTANT` (`FRONT_DESK` can record payments, not authorize refunds).
> - `transport`: `dispatch` and `manage_fleet` restricted to dispatch/management roles; `bill_folio` restricted to `SUPER_ADMIN`, `ORG_ADMIN`, `OPERATIONS_DIRECTOR`, `PROPERTY_MANAGER`, `FRONT_DESK`, `TRANSPORT_DISPATCHER`.
> - `housekeeping`: `assign` & `claim_lost_found`; `maintenance`: `assign` & `verify`; `inventory`: `consume`; `hr`: `report` (excludes `SHAREHOLDER` and operational staff).

---

## 3. Frontend Effective Permission Payload

Returned by `POST /api/v1/auth/login/`, `GET /api/v1/auth/me/`, and `GET /api/v1/auth/permissions/`:

```json
{
  "roles": ["FRONT_DESK"],
  "scoped_roles": [],
  "permissions": ["rooms:read", "reservations:manage", "frontoffice:manage", "payments:create", "..."],
  "resource_matrix": {
    "billing": {
      "scope": "property",
      "department": "billing",
      "read": true,
      "create": true,
      "update": true,
      "delete": true,
      "actions": { "void_charge": false, "night_audit": true }
    }
  },
  "enabled_modules": ["pms", "frontoffice", "rooms", "reservations", "billing", "payments"],
  "allowed_routes": ["/rooms", "/reservations", "/front-office", "/folios", "/payments"],
  "scopes": {
    "platform": false,
    "organization_id": "...",
    "property_ids": ["..."],
    "departments": ["billing", "frontoffice", "housekeeping"]
  }
}
```
