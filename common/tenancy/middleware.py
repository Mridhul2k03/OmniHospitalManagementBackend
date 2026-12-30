"""
Middleware to establish organization and property scope from the authenticated request.
Implements strict ContextVar-backed tenant and property isolation for ASGI/WSGI safety.
"""
import uuid
from django.utils.deprecation import MiddlewareMixin
from django.http import JsonResponse
from common.context import (
    set_current_tenant,
    clear_current_tenant,
    set_current_property,
    clear_current_property,
)
from common.auditing import emit_audit_event


class TenantContextMiddleware(MiddlewareMixin):
    """
    Resolves active tenant (X-Tenant-ID / omni_tenant_id cookie) and optional active
    property (X-Property-ID / omni_property_id cookie) for both session and JWT requests.

    Security invariants:
    - Never trusts X-Tenant-ID or X-Property-ID without validating user authorization.
    - Regular users cannot switch organizations; cross-tenant attempts return 403 and are audited.
    - SuperAdmins must supply an explicit tenant (no implicit fallback to other orgs) and
      cross-tenant accesses are audited.
    - ContextVars are cleared deterministically in process_response and process_exception.
    """
    EXEMPT_PATHS = frozenset({
        "/api/v1/auth/login/",
        "/api/v1/auth/register/",
        "/api/v1/auth/register-institution/",
        "/api/v1/auth/register/send-otp/",
        "/api/v1/auth/register/verify-otp/",
        "/api/v1/auth/send-otp/",
        "/api/v1/auth/verify-otp/",
        "/api/v1/auth/logout/",
        "/api/v1/auth/refresh/",
        "/api/v1/auth/csrf/",
        "/api/v1/auth/password-reset/",
        "/api/v1/auth/password-reset/request/",
        "/api/v1/auth/password-reset/confirm/",
        "/api/v1/auth/health/",
        "/api/v1/auth/ready/",
        "/api/v1/platform/auth/login/",
        "/api/v1/platform/auth/refresh/",
        "/api/v1/platform/auth/logout/",
        "/api/v1/health/",
        "/api/v1/ready/",
    })

    EXEMPT_PREFIXES = (
        "/api/v1/public/",
        "/api/schema/",
        "/admin/",
    )

    @staticmethod
    def _resolve_authenticated_user(request):
        user = getattr(request, "user", None)
        is_authenticated = getattr(user, "is_authenticated", False)
        if callable(is_authenticated):
            is_authenticated = is_authenticated()
        if user and getattr(user, "pk", None) and is_authenticated:
            return user

        # Resolve Bearer token or HttpOnly access_token cookie before DRF dispatch
        try:
            from apps.accounts.authentication import CookieOrBearerJWTAuthentication
            auth_result = CookieOrBearerJWTAuthentication().authenticate(request)
            if auth_result is not None:
                jwt_user, validated_token = auth_result
                if jwt_user and getattr(jwt_user, "pk", None):
                    request._jwt_user = jwt_user
                    request._jwt_token = validated_token
                    return jwt_user
        except Exception:
            # Invalid/expired tokens are handled cleanly by DRF authentication classes (401)
            return None
        return None

    @staticmethod
    def _clean_header_or_cookie(request, header_name, cookie_name):
        raw = request.headers.get(header_name)
        if not raw:
            raw = request.COOKIES.get(cookie_name, "")
        val = (raw or "").strip()
        return None if val in ("", "null", "undefined") else val

    def process_request(self, request):
        clear_current_property()
        clear_current_tenant()
        request.tenant = None
        request.organization = None
        request.property = None

        if request.path in self.EXEMPT_PATHS or any(
            request.path.startswith(p) for p in self.EXEMPT_PREFIXES
        ):
            return None

        user = self._resolve_authenticated_user(request)
        if not user:
            return None

        if not getattr(user, "is_active", True):
            return JsonResponse({"error": "User account is inactive."}, status=403)

        from apps.organizations.models import Organization
        from apps.properties.models import Property
        from common.tenancy.access import user_has_property_access

        requested_tenant_id = self._clean_header_or_cookie(
            request, "X-Tenant-ID", "omni_tenant_id"
        )
        requested_property_id = self._clean_header_or_cookie(
            request, "X-Property-ID", "omni_property_id"
        )
        is_platform_admin = (
            getattr(user, "is_superuser", False)
            or getattr(user, "role", "") == "SUPER_ADMIN"
        )

        tenant = None
        if requested_tenant_id:
            try:
                tenant_uuid = uuid.UUID(requested_tenant_id)
                lookup = {"id": tenant_uuid}
            except (ValueError, AttributeError):
                lookup = {"code": requested_tenant_id.lower()}

            if is_platform_admin:
                tenant = Organization.objects.filter(**lookup, is_active=True).first()
                if not tenant:
                    emit_audit_event(
                        action="TENANT_ACCESS_DENIED",
                        actor=user,
                        resource_type="Organization",
                        resource_id=requested_tenant_id,
                        metadata={"path": request.path, "method": request.method},
                    )
                    return JsonResponse(
                        {"error": "Organization not found or inactive."},
                        status=404,
                    )
                if getattr(user, "organization_id", None) != tenant.id:
                    emit_audit_event(
                        action="SUPERADMIN_CROSS_TENANT_ACCESS",
                        actor=user,
                        organization=tenant,
                        resource_type="Organization",
                        resource_id=str(tenant.id),
                        metadata={
                            "tenant_code": tenant.code,
                            "path": request.path,
                            "method": request.method,
                        },
                    )
            else:
                user_org = getattr(user, "organization", None)
                if not user_org:
                    return JsonResponse(
                        {"error": "Forbidden: User has no active organization."},
                        status=403,
                    )
                is_match = (
                    ("id" in lookup and user_org.id == lookup["id"])
                    or ("code" in lookup and user_org.code.lower() == lookup["code"])
                )
                if not is_match:
                    emit_audit_event(
                        action="CROSS_TENANT_ACCESS_DENIED",
                        actor=user,
                        organization=user_org,
                        resource_type="Organization",
                        resource_id=requested_tenant_id,
                        metadata={"path": request.path, "method": request.method},
                    )
                    return JsonResponse(
                        {"error": "Forbidden: Cross-tenant access not permitted."},
                        status=403,
                    )
                tenant = user_org
        else:
            user_org = getattr(user, "organization", None)
            if user_org:
                tenant = user_org

        # Prevent suspended/expired organizations from accessing unauthorized services,
        # while permitting safe exceptions for ORG_ADMIN subscription recovery & SuperAdmins.
        if tenant is not None and not is_platform_admin:
            from apps.organizations.services import SubscriptionEntitlementService
            is_recovery = (
                SubscriptionEntitlementService.is_recovery_path(request.path)
                and getattr(user, "role", "") in ("ORG_ADMIN",)
            )
            if not is_recovery:
                entitlements = SubscriptionEntitlementService.get_effective_entitlements(tenant)
                if not entitlements["is_accessible"]:
                    emit_audit_event(
                        action="SUSPENDED_TENANT_ACCESS_BLOCKED",
                        actor=user,
                        organization=tenant,
                        resource_type="Organization",
                        resource_id=str(tenant.id),
                        metadata={"path": request.path, "status": entitlements["status"]},
                    )
                    return JsonResponse(
                        {
                            "error": "Organization account is suspended or subscription expired.",
                            "code": "SUBSCRIPTION_INACTIVE",
                            "subscription_status": entitlements["status"],
                        },
                        status=403,
                    )

        if tenant is not None:
            request.tenant = tenant
            request.organization = tenant
            set_current_tenant(tenant)

        if requested_property_id:
            if not tenant:
                return JsonResponse(
                    {"error": "Forbidden: Active organization context is required for property selection."},
                    status=403,
                )
            try:
                prop_uuid = uuid.UUID(requested_property_id)
                prop_lookup = {"id": prop_uuid}
            except (ValueError, AttributeError):
                prop_lookup = {"code": requested_property_id.upper()}

            prop = Property.all_objects.filter(
                organization=tenant,
                is_active=True,
                **prop_lookup,
            ).first()
            if not prop:
                emit_audit_event(
                    action="CROSS_PROPERTY_ACCESS_DENIED",
                    actor=user,
                    organization=tenant,
                    resource_type="Property",
                    resource_id=requested_property_id,
                    metadata={"path": request.path, "method": request.method, "reason": "not_in_org"},
                )
                clear_current_property()
                clear_current_tenant()
                return JsonResponse(
                    {"error": "Forbidden: Property not found in active organization."},
                    status=403,
                )
            if not user_has_property_access(user, prop):
                emit_audit_event(
                    action="CROSS_PROPERTY_ACCESS_DENIED",
                    actor=user,
                    organization=tenant,
                    resource_type="Property",
                    resource_id=str(prop.id),
                    metadata={"path": request.path, "method": request.method, "reason": "not_assigned"},
                )
                clear_current_property()
                clear_current_tenant()
                return JsonResponse(
                    {"error": "Forbidden: Cross-property access not permitted."},
                    status=403,
                )
            request.property = prop
            set_current_property(prop)

        return None

    def process_response(self, request, response):
        clear_current_property()
        clear_current_tenant()
        return response

    def process_exception(self, request, exception):
        clear_current_property()
        clear_current_tenant()
        return None


# Backward compatibility alias
TenantMiddleware = TenantContextMiddleware
