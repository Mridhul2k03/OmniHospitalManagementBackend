from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import (
    Organization,
    OrganizationSubscription,
    SubscriptionBillingRecord,
    SubscriptionPlan,
)


@admin.register(Organization)
class OrganizationAdmin(ModelAdmin):
    list_display = ('name', 'code', 'subscription_tier', 'contact_email', 'is_active', 'created_at')
    list_filter = ('subscription_tier', 'is_active')
    search_fields = ('name', 'code', 'contact_email')


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(ModelAdmin):
    list_display = ('code', 'name', 'monthly_price', 'annual_price', 'max_properties', 'max_users', 'max_rooms', 'is_active')
    list_filter = ('is_active', 'currency')


@admin.register(OrganizationSubscription)
class OrganizationSubscriptionAdmin(ModelAdmin):
    list_display = ('organization', 'plan', 'status', 'billing_cycle', 'contracted_monthly_amount', 'trial_ends_at', 'expires_at')
    list_filter = ('status', 'billing_cycle')
    search_fields = ('organization__name', 'organization__code')


@admin.register(SubscriptionBillingRecord)
class SubscriptionBillingRecordAdmin(ModelAdmin):
    list_display = ('invoice_number', 'organization', 'amount', 'currency', 'status', 'paid_at', 'created_at')
    list_filter = ('status', 'currency')
    search_fields = ('invoice_number', 'organization__name', 'organization__code')
