# OMNI HMOS — Final Security Audit Report (Segment 14)

**Audit Scope**: Full OMNI HMOS backend following Segments 01–14 hardening.

---

## Security Controls Verification Matrix

| Security Domain | Status | Implemented Controls & Verification |
| :--- | :--- | :--- |
| **Broken Object-Level Authorization (IDOR)** | Verified | `TenantScopedManager.for_user()`, `filter_queryset_by_property_scope`, `validate_tenant_and_property_access`, cross-property folio/room/event/dividend/report `403`/`404` enforcement. |
| **Cross-Tenant Data Leakage** | Verified | `TenantMiddleware` ignores untrusted `X-Tenant-ID` unless authorized; `SUPER_ADMIN` cross-tenant switch emits `SUPERADMIN_CROSS_TENANT_ACCESS`; cache keys & storage paths embed `organization_id`; Celery fails closed without `organization_id`. |
| **Cross-Property Data Leakage** | Verified | `User.assigned_properties`, `X-Property-ID` header validation, `ShareholderProfile.authorized_properties`, `ExecutiveAssignment.assigned_regions`, property-scoped WebSocket channels (`notifications_property_{id}`). |
| **Privilege Escalation** | Verified | Public `/auth/register/` forces `ORG_ADMIN` and ignores caller `role`; `UserViewSet` & `UserRoleAssignmentViewSet` restrict `SUPER_ADMIN` assignment; default-deny `common/permissions/policy.py` across 20 roles. |
| **Mass Assignment** | Hardened (Seg 14) | Read-only `organization` on `PropertySerializer`, `GuestProfileSerializer`, corporate governance serializers, plus `perform_update` org-lock & `RoomViewSet.perform_update` transition/property checks. |
| **Authentication Bypass** | Verified | `CookieOrBearerJWTAuthentication` validates JWT signature, `user.is_active`, and `token_version` revocation; `HMOSGatewayConsumer` enforces `token_version` & `organization.is_active`. |
| **CSRF Protection** | Verified | Cookie-authenticated unsafe HTTP requests enforce Django `CSRFCheck` (`X-CSRFToken` via `/api/v1/auth/csrf/`); `AllowedHostsOriginValidator` protects ASGI WebSockets. |
| **CORS Configuration** | Verified | `CORS_ALLOW_ALL_ORIGINS` is disabled in `base.py`/`production.py`; explicit `CORS_ALLOWED_ORIGINS` allowlist with `CORS_ALLOW_CREDENTIALS=True`. |
| **SQL Injection** | Verified | Codebase scan confirmed zero `.raw()`, zero `.extra()`, zero string-formatted SQL queries; only two hardcoded `"SELECT 1"` health probes use `cursor.execute`. |
| **OTP Brute-Force Protection** | Verified | HMAC-SHA256 hashed OTPs (`RegistrationOTP`), expiry window, resend cooldown, max verification attempts (`429`), single-use verification tokens. |
| **API Rate Limiting** | Hardened (Seg 14) | `AnonRateThrottle`, `UserRateThrottle`, and `ScopedRateThrottle` (`auth_otp`, `auth_login`) configured in `base.py`/`production.py` returning `429 RATE_LIMITED`. |
| **WebSocket Authorization** | Verified | `HMOSGatewayConsumer` prefers `Bearer` header, `access_token` cookie, or `Sec-WebSocket-Protocol`; disables `?token=` in `production.py`; audits denied subscriptions (`WS_SUBSCRIPTION_DENIED`). |
| **Sensitive Info Exposure** | Verified | OTPs/passwords/tokens excluded from logs; `sanitize_event_payload()` redacts secrets & raw phones from events; guest ID docs, visitor phones, & employee PII masked for non-cleared roles. |
| **File Upload Validation** | Verified | `common/storage/__init__.py` provides `validate_uploaded_file()` (extension allowlist, size limit, empty-file & traversal rejection) and `tenant_upload_path()` / `assert_tenant_storage_path()`. |
| **Secrets Management** | Verified | `.env` gitignored; `.env.example` holds placeholders only; `validate_production_environment` warns on dev `DJANGO_SECRET_KEY`. |
| **Secure Production Cookies** | Verified | `production.py` enforces `SESSION_COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`, `HttpOnly` auth cookies, `Strict`/`Lax` SameSite, `SECURE_SSL_REDIRECT=True`, `HSTS`. |
| **Dependency Vulnerabilities** | Partially Checked | `pip check` reports `No broken requirements found.`; offline static audit only — no live `pip-audit`/CVE database scan executed in this offline environment. |
| **Audit Logging** | Verified | Persistent `PlatformAuditLog` + structured JSON `hmos.audit` logs across auth, role updates, voids/refunds, HR reports, OTA sync blocks, WS denials, & tenant tasks. |

---

## Residual Risks & Non-Waived Conditions

1. **`pip-audit` / External Advisory Scan Not Executed**: Requires external PyPI advisory network access or pre-deployment CI SCA scan (`pip-audit` / container image scan).
2. **Live PostgreSQL & Redis Verification**: Concurrency, row locking (`SELECT ... FOR UPDATE`), and Redis PubSub/Celery worker execution were validated via SQLite/InMemory/Celery-eager tests locally; staging verification against PostgreSQL 16 + Redis 7 containers is required before production go-live.
3. **Production `.env` Secrets**: `manage.py check --deploy --settings=config.settings.production` emits expected warnings (`hmos.W001`–`W004`) when evaluated against the local development `.env`; production deployment must supply live non-loopback PostgreSQL/Redis URIs and a random secret key.
