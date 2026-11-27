from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import Organization


@admin.register(Organization)
class OrganizationAdmin(ModelAdmin):
    list_display = ('name', 'code', 'subscription_tier', 'contact_email', 'is_active', 'created_at')
    list_filter = ('subscription_tier', 'is_active')
    search_fields = ('name', 'code', 'contact_email')
