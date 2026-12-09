# Authentication, OTP Registration, and User Management Architecture

**Document Status**: Segment 05 Deliverable  
**Platform**: OMNI HMOS Backend (Django 6.1.1 / DRF / SimpleJWT)

---

## 1. Authentication & Session Lifecycle

OMNI HMOS supports dual-mode authentication combining **Bearer JWT tokens** (for API/mobile/SPA header auth) and **HttpOnly cookies** (`access_token`, `refresh_token`) protected by CSRF double-submit verification for browser sessions.

```mermaid
sequenceDiagram
    autonumber
    participant Client as Browser / API Client
    participant MW as TenantContextMiddleware
    participant Auth as Auth Views (/api/v1/auth/*)
    participant JWT as CookieOrBearerJWTAuthentication
    participant DB as User / TokenBlacklist

    Client->>Auth: POST /login/ (email, password)
    Auth->>DB: Authenticate active User & active Organization
    DB-->>Auth: User (token_version, role, assigned_properties)
    Auth-->>Client: 200 OK + JSON (access, refresh, user, permissions, enabled_modules) + HttpOnly cookies

    Client->>MW: API Request (Bearer token OR access_token cookie + X-CSRFToken)
    MW->>JWT: Resolve User + validate token_version & user.is_active
    JWT-->>MW: Authenticated User (401 if revoked/inactive, 403 if CSRF invalid on cookie mutation)
    MW-->>Client: Scoped Response

    Client->>Auth: POST /refresh/ (refresh body OR refresh_token cookie)
    Auth->>DB: Validate active User, token_version, blacklist check
    Auth->>DB: Rotate refresh token & blacklist prior token (BLACKLIST_AFTER_ROTATION=True)
    Auth-->>Client: 200 OK + rotated access/refresh + updated HttpOnly cookies

    Client->>Auth: POST /logout/ (refresh, optional logout_all=true)
    Auth->>DB: Blacklist refresh token (+ bump token_version if logout_all)
    Auth-->>Client: 200 OK + delete access_token & refresh_token cookies
```

### Security Controls

| Control | Implementation | Location |
| :--- | :--- | :--- |
| **Refresh Rotation & Blacklisting** | `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`, `rest_framework_simplejwt.token_blacklist` | `config/settings/base.py` |
| **Immediate Session Revocation** | `User.token_version` claim checked on every JWT authentication & refresh; incremented on password change, reset, deactivation, and `logout_all` via `revoke_user_tokens()` | `apps/accounts/models.py`, `authentication.py`, `services.py` |
| **Dual Auth + CSRF Enforcement** | Bearer requests skip CSRF; cookie-only unsafe requests (`POST/PUT/PATCH/DELETE`) run Django `CSRFCheck`; initialized via `GET /api/v1/auth/csrf/` | `apps/accounts/authentication.py`, `views.py` |
| **CORS & Cookie Hardening** | `CORS_ALLOW_HEADERS` allows `x-tenant-id`, `x-property-id`, `x-correlation-id`; production enforces `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SameSite=Strict` auth cookies | `config/settings/base.py`, `production.py` |
| **No Secret Logging** | SMS dispatch logs only masked destination (`mask_target`); raw OTPs, passwords, and tokens are never logged | `apps/accounts/services.py` |

---

## 2. OTP Registration & Password Reset Flows

All one-time passcodes use 6-digit `secrets.randbelow` codes hashed via **HMAC-SHA256** (`SECRET_KEY` + `{channel}:{target}:{otp}`), compared with `hmac.compare_digest` inside row-locked transactions (`select_for_update`), with resend cooldown (`30s`), expiry (`600s`), max attempts (`5`), and single-use `verification_token` (`900s`).

```mermaid
flowchart TD
    A["Client requests OTP<br/>POST /register/send-otp/ or /password-reset/request/"] --> B{"Active cooldown<br/>or duplicate?"}
    B -- "Cooldown active" --> C["429 Throttled"]
    B -- "Register duplicate" --> D["400 ValidationError"]
    B -- "Reset unknown target" --> E["200 Masked OK (No OTP issued, anti-enumeration)"]
    B -- "Valid target" --> F["Invalidate prior OTPs<br/>Store HMAC-SHA256 hash in RegistrationOTP"]
    F --> G["Dispatch via Email / SMS<br/>(masked target in logs only)"]

    G --> H{"Verify mode"}
    H -- "Two-step" --> I["POST /verify-otp/<br/>Returns single-use verification_token"]
    I --> J["POST /register/ or /password-reset/confirm/<br/>Consume token atomically"]
    H -- "Inline" --> J
    J --> K{"Valid password<br/>& purpose match?"}
    K -- "No" --> L["400 Error (wrong/expired/replayed)"]
    K -- "Yes" --> M["Atomic Tx:<br/>Register -> Organization + ORG_ADMIN<br/>Reset -> Update password + revoke_user_tokens"]
```

---

## 3. User Context & Endpoint Reference

Both `POST /api/v1/auth/login/` (`CustomTokenObtainPairView`) and `GET /api/v1/auth/me/` (`CurrentUserView`) return consistent hydrated frontend state via [apps/accounts/capabilities.py](file:///d:/ILA%20SAAS/OmniHospitalManagement/OmniHospitalManagementBackend/apps/accounts/capabilities.py):

- `user`: Identity, verification flags, role, organization ID/name, `assigned_property_ids`
- `organization` / `active_tenant` / `accessible_tenants`
- `accessible_properties` / `active_property`
- `roles`, `permissions` (role-derived capability scopes), and `enabled_modules` (subscription-tier intersected with role visibility)

### User Management Safeguards (`UserViewSet`)

- Organization admins are scoped to non-SuperAdmin users within their active organization and cannot assign cross-organization `assigned_properties`, set `role='SUPER_ADMIN'`, self-deactivate, or alter `SUPER_ADMIN` accounts.
- `POST /api/v1/auth/users/<id>/activate/`, `/deactivate/`, `/toggle-active/`, and `/reset-password/` validate password policies and immediately call `revoke_user_tokens(..., bump_version=True)` upon deactivation or password reset.
