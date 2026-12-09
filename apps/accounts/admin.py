from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm
from .models import User, RegistrationOTP, UserRoleAssignment


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm
    list_display = ('email', 'username', 'role', 'organization', 'is_email_verified', 'is_phone_verified', 'is_active', 'is_staff')
    list_filter = ('role', 'is_active', 'is_staff', 'is_email_verified', 'is_phone_verified', 'organization')
    search_fields = ('email', 'username', 'first_name', 'last_name', 'phone_number')
    readonly_fields = ('date_joined', 'last_login')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('HMOS Tenancy & Role', {
            'fields': (
                'organization', 'assigned_properties', 'role',
                'phone_number', 'is_email_verified', 'is_phone_verified',
            )
        }),
    )
    filter_horizontal = ('groups', 'user_permissions', 'assigned_properties')


@admin.register(RegistrationOTP)
class RegistrationOTPAdmin(ModelAdmin):
    list_display = ('channel', 'target', 'purpose', 'is_verified', 'is_consumed', 'attempts', 'expires_at', 'created_at')
    list_filter = ('channel', 'purpose', 'is_verified', 'is_consumed')
    search_fields = ('target',)
    readonly_fields = ('id', 'otp_hash', 'verification_token', 'created_at', 'verified_at', 'consumed_at')


@admin.register(UserRoleAssignment)
class UserRoleAssignmentAdmin(ModelAdmin):
    list_display = ('user', 'organization', 'property', 'department', 'role', 'is_active', 'created_at')
    list_filter = ('role', 'department', 'is_active', 'organization')
    search_fields = ('user__email', 'user__username', 'department')
