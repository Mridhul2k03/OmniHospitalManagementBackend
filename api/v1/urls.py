"""
Centralized API v1 URL routing for Hospitality Management Operating System (HMOS).
Preserves all existing route paths, route names, and frontend contracts.
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.accounts.views import HealthCheckView, ReadinessCheckView, TenantViewSet
from apps.billing.urls import folio_urlpatterns
from apps.billing.views import GLExportView
from apps.corporate.urls import executive_urlpatterns, shareholder_urlpatterns
from apps.operations.urls import (
    dining_urlpatterns,
    kot_urlpatterns,
    housekeeping_urlpatterns,
    maintenance_urlpatterns,
    transport_urlpatterns,
    spa_urlpatterns,
    security_urlpatterns,
    inventory_urlpatterns,
    events_urlpatterns,
    cloakroom_urlpatterns,
    channels_urlpatterns,
    hr_urlpatterns,
)

tenant_router = DefaultRouter()
tenant_router.register(r'', TenantViewSet, basename='api-tenant')

urlpatterns = [
    # Health Probes & Multi-Tenancy Gateway
    path('health/', HealthCheckView.as_view(), name='root-health-check'),
    path('ready/', ReadinessCheckView.as_view(), name='root-readiness-check'),
    path('tenants/', include(tenant_router.urls)),
    path('platform/', include('apps.platform_admin.urls')),

    # Domain Routes
    path('auth/', include('apps.accounts.urls')),
    path('organizations/', include('apps.organizations.urls')),
    path('corporate/', include('apps.corporate.urls')),
    path('executive/', include(executive_urlpatterns)),
    path('shareholder/', include(shareholder_urlpatterns)),
    path('', include('apps.properties.urls')),
    path('rooms/', include('apps.rooms.urls')),
    path('availability/', include('apps.availability.urls')),
    path('guests/', include('apps.guests.urls')),
    path('reservations/', include('apps.reservations.urls')),
    path('billing/', include('apps.billing.urls')),
    path('folios/', include(folio_urlpatterns)),
    path('finance/gl-export/', GLExportView.as_view({'get': 'list'}), name='finance-gl-export'),
    path('payments/', include('apps.payments.urls')),
    path('frontoffice/', include('apps.frontoffice.urls')),

    # Dynamic Pricing & Guest Loyalty
    path('pricing/', include('apps.pricing.urls')),
    path('loyalty/', include('apps.loyalty.urls')),

    # Operations & Facilities Modules
    path('dining/', include(dining_urlpatterns)),
    path('kot/', include(kot_urlpatterns)),
    path('housekeeping/', include(housekeeping_urlpatterns)),
    path('maintenance/', include(maintenance_urlpatterns)),
    path('transport/', include(transport_urlpatterns)),
    path('spa/', include(spa_urlpatterns)),
    path('security/', include(security_urlpatterns)),
    path('inventory/', include(inventory_urlpatterns)),
    path('events/', include(events_urlpatterns)),
    path('cloakroom/', include(cloakroom_urlpatterns)),
    path('channels/', include(channels_urlpatterns)),
    path('hr/', include(hr_urlpatterns)),
]
