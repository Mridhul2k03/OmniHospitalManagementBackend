"""
Centralized OpenAPI 3.0 schema customization for OMNI HMOS (`drf-spectacular`).
Registers Cookie/Bearer JWT authentication, domain tags, unique operationIds,
tenant/property header documentation, and clean APIView schema fallbacks.
"""
from typing import Any, List
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework.generics import GenericAPIView
from rest_framework.views import APIView


class CookieOrBearerJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    """OpenAPI security scheme for dual Cookie + Bearer JWT authentication."""
    target_class = 'apps.accounts.authentication.CookieOrBearerJWTAuthentication'
    name = 'BearerAuth'

    def get_security_definition(self, auto_schema) -> dict:
        return {
            'type': 'http',
            'scheme': 'bearer',
            'bearerFormat': 'JWT',
            'description': (
                'Dual-mode authentication: supply `Authorization: Bearer <access_token>` header '
                'or authenticate via HttpOnly `access_token` cookie (with `X-CSRFToken` on unsafe methods).'
            ),
        }


_TAG_MAP = {
    'auth': 'Authentication & User Context',
    'tenants': 'Multi-Tenancy Gateway',
    'platform': 'SaaS Platform Admin',
    'organizations': 'Organizations & Subscriptions',
    'corporate': 'Corporate Governance',
    'executive': 'Executive Analytics',
    'shareholder': 'Shareholder Portal',
    'properties': 'Properties & Infrastructure',
    'buildings': 'Properties & Infrastructure',
    'floors': 'Properties & Infrastructure',
    'rooms': 'Rooms & Rate Plans',
    'availability': 'Availability & Inventory',
    'guests': 'Guest CRM',
    'reservations': 'Reservations Engine',
    'frontoffice': 'Front Office & Stays',
    'billing': 'Unified Billing & Folios',
    'folios': 'Unified Billing & Folios',
    'finance': 'Finance & GL Export',
    'payments': 'Payments & Refunds',
    'pricing': 'Dynamic Pricing',
    'loyalty': 'Loyalty & Guest Reviews',
    'dining': 'Dining POS',
    'kot': 'Kitchen Display (KOT/KDS)',
    'housekeeping': 'Housekeeping & Lost-Found',
    'maintenance': 'Maintenance & Engineering',
    'transport': 'Transport & Fleet',
    'spa': 'Spa & Wellness',
    'security': 'Security Gate Logs',
    'cloakroom': 'Cloakroom & Luggage',
    'inventory': 'Inventory & Procurement',
    'events': 'Banquets, Events & Real-Time Replay',
    'channels': 'OTA Channels Config',
    'hr': 'Human Resources & Attendance',
    'health': 'Health & Readiness Probes',
    'ready': 'Health & Readiness Probes',
}


class HMOSAutoSchema(AutoSchema):
    """Custom AutoSchema providing consistent tags, unique operation IDs, and APIView defaults."""

    def get_tags(self) -> List[str]:
        parts = [p for p in self.path.strip('/').split('/') if p]
        if len(parts) >= 3 and parts[0] == 'api' and parts[1] == 'v1':
            segment = parts[2]
            if segment in _TAG_MAP:
                return [_TAG_MAP[segment]]
        return super().get_tags()

    def get_operation_id(self) -> str:
        op_id = super().get_operation_id()
        # Distinguish detail-by-id routes sharing a single APIView class
        if ('{id}' in self.path or '{pk}' in self.path) and not isinstance(self.view, GenericAPIView):
            if not op_id.endswith('_by_id'):
                return f"{op_id}_by_id"
        if 'digital-check-in' in self.path and '{id}' in self.path:
            return f"{op_id}_by_id"
        return op_id

    def _get_serializer(self) -> Any:
        view = self.view
        if isinstance(view, APIView) and not isinstance(view, GenericAPIView):
            if not (
                callable(getattr(view, 'get_serializer', None))
                or callable(getattr(view, 'get_serializer_class', None))
                or hasattr(view, 'serializer_class')
            ):
                return OpenApiTypes.OBJECT
        return super()._get_serializer()

    def get_override_parameters(self):
        params = list(super().get_override_parameters())
        # Document optional multi-tenant context headers on authenticated API v1 routes
        if self.path.startswith('/api/v1/') and not any(
            pub in self.path for pub in ('/auth/login', '/auth/register', '/auth/send-otp', '/auth/verify-otp', '/health', '/ready')
        ):
            existing_names = {getattr(p, 'name', None) for p in params}
            if 'X-Tenant-ID' not in existing_names:
                params.append(
                    OpenApiParameter(
                        name='X-Tenant-ID',
                        type=OpenApiTypes.STR,
                        location=OpenApiParameter.HEADER,
                        required=False,
                        description='Organization UUID or slug code for tenant scoping (validated against user access).',
                    )
                )
            if 'X-Property-ID' not in existing_names:
                params.append(
                    OpenApiParameter(
                        name='X-Property-ID',
                        type=OpenApiTypes.UUID,
                        location=OpenApiParameter.HEADER,
                        required=False,
                        description='Active Property UUID filter for multi-property authorized users.',
                    )
                )
        return params
