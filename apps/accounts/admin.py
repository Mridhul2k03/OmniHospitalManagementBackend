from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from unfold.admin import ModelAdmin
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    list_display = ('email', 'username', 'role', 'organization', 'is_active', 'is_staff')
    list_filter = ('role', 'is_active', 'is_staff', 'organization')
    search_fields = ('email', 'username', 'first_name', 'last_name')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('HMOS Tenancy & Role', {'fields': ('organization', 'role', 'phone_number')}),
    )
