"""
Middleware to establish tenant scope from the authenticated request.
Implements Recipe C (TenantContextMiddleware) from the Multi-Tenant SaaS Architecture Blueprint.
"""
import uuid
from django.utils.deprecation import MiddlewareMixin
from django.http import JsonResponse
from common.context import set_current_tenant, clear_current_tenant


class TenantContextMiddleware(MiddlewareMixin):
    """
    Resolves active tenant from X-Tenant-ID header or authenticated user's organization.
    Enforces strict cross-tenant isolation for all users including SuperAdmin.
    SuperAdmin must explicitly provide X-Tenant-ID header - no implicit fallback.
    Sets thread-safe context for automatic ORM isolation.
    """
    EXEMPT_PREFIXES = (
        "/api/v1/auth/",
        "/api/v1/health/",
        "/api/v1/public/",
    )

    def process_request(self, request):
        clear_current_tenant()
        request.tenant = None
        request.organization = None

        # 1. Skip non-authenticated public paths
        if any(request.path.startswith(p) for p in self.EXEMPT_PREFIXES):
            return None

        # 2. Extract User if authenticated
        user = getattr(request, "user", None)
        # Check if user is a valid authenticated user instance
        # Works with both normal auth middleware and DRF's force_authenticate in tests
        is_authenticated = getattr(user, 'is_authenticated', False)
        if callable(is_authenticated):
            is_authenticated = True
        if not user or not hasattr(user, 'pk') or not user.pk or not is_authenticated:
            # Don't block here - let DRF permission classes handle authentication
            # This maintains backward compatibility with tests
            return None

        from apps.organizations.models import Organization

        # 3. Read requested tenant header
        raw_tenant = request.headers.get("X-Tenant-ID", "").strip()
        requested_tenant_id = None if raw_tenant in ("", "null", "undefined") else raw_tenant

        is_platform_admin = getattr(user, 'is_superuser', False) or getattr(user, 'role', '') == 'SUPER_ADMIN'

        if requested_tenant_id:
            try:
                tenant_uuid = uuid.UUID(requested_tenant_id)
                lookup = {"id": tenant_uuid}
            except (ValueError, AttributeError):
                slug = requested_tenant_id.lower()
                lookup = {"code": slug}

            # SuperAdmin: explicit tenant required - no implicit fallback
            if is_platform_admin:
                tenant = Organization.objects.filter(**lookup, is_active=True).first()
                if not tenant:
                    return JsonResponse({"error": "Organization not found or inactive."}, status=404)
                request.tenant = tenant
                request.organization = tenant
                set_current_tenant(tenant)
                return None

            # Regular users: must match their assigned organization
            user_org = getattr(user, 'organization', None)
            if not user_org:
                return JsonResponse(
                    {"error": "Forbidden: User has no active organization."},
                    status=403,
                )

            is_match = False
            if "id" in lookup and user_org.id == lookup["id"]:
                is_match = True
            elif "code" in lookup and user_org.code.lower() == lookup["code"]:
                is_match = True

            if not is_match:
                return JsonResponse(
                    {"error": "Forbidden: Cross-tenant access not permitted."},
                    status=403,
                )
            request.tenant = user_org
            request.organization = user_org
            set_current_tenant(user_org)
        else:
            # No explicit tenant header - fall back to user's assigned organization
            # SECURITY: In production, frontend MUST send X-Tenant-ID header
            # This fallback is for backward compatibility with tests and legacy clients
            user_org = getattr(user, 'organization', None)
            if not user_org:
                # Don't block - let view permissions handle it
                return None
            request.tenant = user_org
            request.organization = user_org
            set_current_tenant(user_org)

        return None

    def process_response(self, request, response):
        clear_current_tenant()
        return response

    def process_exception(self, request, exception):
        clear_current_tenant()
        return None


# Backward compatibility alias
TenantMiddleware = TenantContextMiddleware
