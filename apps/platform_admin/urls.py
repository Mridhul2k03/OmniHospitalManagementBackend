"""
URL routing for the Platform SuperAdmin Subsystem (/api/v1/platform/*).
Implements Section 6 of Multi-Tenant SaaS Architecture Blueprint.
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from apps.accounts.views import CookieTokenRefreshView, LogoutView
from .views import (
    PlatformSuperAdminLoginView,
    PlatformSuperAdminMeView,
    PlatformStatsView,
    PlatformTenantViewSet,
    PlatformPlanViewSet,
    PlatformBillingRecordViewSet,
    PlatformUserViewSet,
    PlatformAuditLogViewSet,
    PlatformSystemHealthView,
)

router = DefaultRouter()
router.register(r'tenants', PlatformTenantViewSet, basename='platform-tenants')
router.register(r'plans', PlatformPlanViewSet, basename='platform-plans')
router.register(r'billing-records', PlatformBillingRecordViewSet, basename='platform-billing-records')
router.register(r'users', PlatformUserViewSet, basename='platform-users')

urlpatterns = [
    # Dedicated Super Admin Auth (supports organization=None)
    path('auth/login/', PlatformSuperAdminLoginView.as_view(), name='platform-auth-login'),
    path('auth/me/', PlatformSuperAdminMeView.as_view(), name='platform-auth-me'),
    path('auth/refresh/', CookieTokenRefreshView.as_view(), name='platform-auth-refresh'),
    path('auth/logout/', LogoutView.as_view(), name='platform-auth-logout'),

    # Super Admin Dashboard & Management APIs
    path('stats/', PlatformStatsView.as_view(), name='platform-stats'),
    path('audit-logs/', PlatformAuditLogViewSet.as_view(), name='platform-audit-logs'),
    path('health/', PlatformSystemHealthView.as_view(), name='platform-health'),
    path('system/health/', PlatformSystemHealthView.as_view(), name='platform-system-health'),
    path('', include(router.urls)),
]
