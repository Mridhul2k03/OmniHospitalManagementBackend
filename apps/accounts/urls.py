from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    CSRFTokenView,
    CustomTokenObtainPairView,
    CookieTokenRefreshView,
    CurrentUserView,
    EffectivePermissionsView,
    RegisterView,
    SendRegistrationOTPView,
    VerifyRegistrationOTPView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
    UserViewSet,
    UserRoleAssignmentViewSet,
    LogoutView,
    SwitchTenantView,
    SwitchPropertyView,
    HealthCheckView,
    ReadinessCheckView,
    TenantViewSet,
    ChangePasswordView,
)

router = DefaultRouter()
router.register(r'users', UserViewSet, basename='user')
router.register(r'role-assignments', UserRoleAssignmentViewSet, basename='role-assignment')
router.register(r'tenants', TenantViewSet, basename='tenant')

urlpatterns = [
    path('csrf/', CSRFTokenView.as_view(), name='csrf_token'),
    path('login/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('register/', RegisterView.as_view(), name='register'),
    path('register-institution/', RegisterView.as_view(), name='register_institution'),
    path('register/send-otp/', SendRegistrationOTPView.as_view(), name='register_send_otp'),
    path('register/verify-otp/', VerifyRegistrationOTPView.as_view(), name='register_verify_otp'),
    path('send-otp/', SendRegistrationOTPView.as_view(), name='send_otp'),
    path('verify-otp/', VerifyRegistrationOTPView.as_view(), name='verify_otp'),
    path('password-reset/', PasswordResetRequestView.as_view(), name='password_reset'),
    path('password-reset/request/', PasswordResetRequestView.as_view(), name='password_reset_request'),
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('logout/', LogoutView.as_view(), name='token_logout'),
    path('refresh/', CookieTokenRefreshView.as_view(), name='token_refresh'),
    path('me/', CurrentUserView.as_view(), name='current_user'),
    path('permissions/', EffectivePermissionsView.as_view(), name='effective_permissions'),
    path('change-password/', ChangePasswordView.as_view(), name='change_password'),
    path('switch-tenant/', SwitchTenantView.as_view(), name='switch_tenant'),
    path('switch-property/', SwitchPropertyView.as_view(), name='switch_property'),
    path('health/', HealthCheckView.as_view(), name='health_check'),
    path('ready/', ReadinessCheckView.as_view(), name='readiness_check'),
    path('', include(router.urls)),
]
