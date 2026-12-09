"""
Organization / Tenant entity and configurable SaaS subscription & entitlement models.
"""
import uuid
from decimal import Decimal
from django.db import models


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255, unique=True)
    code = models.SlugField(max_length=64, unique=True, help_text="Unique organizational slug/subdomain identifier")
    legal_name = models.CharField(max_length=255, blank=True)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=32, blank=True)
    address = models.TextField(blank=True)
    subscription_tier = models.CharField(
        max_length=32,
        choices=[
            ('STARTER', 'Starter'),
            ('PROFESSIONAL', 'Professional'),
            ('ENTERPRISE', 'Enterprise'),
        ],
        default='ENTERPRISE'
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Organization"
        verbose_name_plural = "Organizations"
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.code})"


class SubscriptionPlan(models.Model):
    """
    Centralized configurable SaaS subscription plan & feature entitlements.
    Preserves STARTER, PROFESSIONAL, and ENTERPRISE tier identifiers without
    hardcoding commercial pricing or limits in application code.
    """
    TIER_CHOICES = [
        ('STARTER', 'Starter'),
        ('PROFESSIONAL', 'Professional'),
        ('ENTERPRISE', 'Enterprise'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=32, choices=TIER_CHOICES, unique=True, db_index=True)
    name = models.CharField(max_length=128)
    description = models.TextField(blank=True)

    # Configured pricing (defaults to 0.00 until configured by Platform Admin)
    monthly_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    annual_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    currency = models.CharField(max_length=3, default='USD')

    # Configurable entitlements (null limits = unrestricted unless configured)
    enabled_modules = models.JSONField(default=list, blank=True)
    max_properties = models.PositiveIntegerField(null=True, blank=True)
    max_users = models.PositiveIntegerField(null=True, blank=True)
    max_rooms = models.PositiveIntegerField(null=True, blank=True)
    feature_flags = models.JSONField(default=dict, blank=True)

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Subscription Plan"
        verbose_name_plural = "Subscription Plans"
        ordering = ['monthly_price', 'code']
        constraints = [
            models.CheckConstraint(condition=models.Q(monthly_price__gte=0), name='plan_nonneg_monthly_price'),
            models.CheckConstraint(condition=models.Q(annual_price__gte=0), name='plan_nonneg_annual_price'),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"


class OrganizationSubscription(models.Model):
    """Tracks live subscription lifecycle, trial window, expiry, and tenant-specific entitlement overrides."""
    STATUS_CHOICES = [
        ('TRIAL', 'Trial'),
        ('ACTIVE', 'Active'),
        ('PAST_DUE', 'Past Due'),
        ('SUSPENDED', 'Suspended'),
        ('CANCELLED', 'Cancelled'),
        ('EXPIRED', 'Expired'),
    ]
    BILLING_CYCLE_CHOICES = [
        ('MONTHLY', 'Monthly'),
        ('ANNUAL', 'Annual'),
        ('CUSTOM', 'Custom Contract'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.OneToOneField(
        Organization,
        on_delete=models.CASCADE,
        related_name='subscription',
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='subscriptions',
    )
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='ACTIVE', db_index=True)
    billing_cycle = models.CharField(max_length=16, choices=BILLING_CYCLE_CHOICES, default='MONTHLY')
    contracted_monthly_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Actual configured monthly recurring charge when customized per tenant.",
    )

    trial_starts_at = models.DateTimeField(null=True, blank=True)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)

    # Optional per-tenant overrides (take precedence over plan defaults when set)
    custom_max_properties = models.PositiveIntegerField(null=True, blank=True)
    custom_max_users = models.PositiveIntegerField(null=True, blank=True)
    custom_max_rooms = models.PositiveIntegerField(null=True, blank=True)
    custom_enabled_modules = models.JSONField(null=True, blank=True)
    custom_feature_flags = models.JSONField(null=True, blank=True)

    upgraded_at = models.DateTimeField(null=True, blank=True)
    downgraded_at = models.DateTimeField(null=True, blank=True)
    suspended_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Organization Subscription"
        verbose_name_plural = "Organization Subscriptions"
        ordering = ['-created_at']

    def __str__(self):
        plan_code = self.plan.code if self.plan else self.organization.subscription_tier
        return f"{self.organization.code}: {plan_code} [{self.status}]"


class SubscriptionBillingRecord(models.Model):
    """Authoritative SaaS subscription financial transaction records backing ARR/MRR reporting."""
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PAID', 'Paid'),
        ('VOID', 'Void'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name='billing_records',
    )
    subscription = models.ForeignKey(
        OrganizationSubscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='billing_records',
    )
    invoice_number = models.CharField(max_length=64, unique=True, db_index=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default='USD')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Subscription Billing Record"
        verbose_name_plural = "Subscription Billing Records"
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gte=0), name='sub_billing_nonneg_amount'),
        ]

    def __str__(self):
        return f"{self.invoice_number} ({self.organization.code}: {self.amount} {self.currency} [{self.status}])"
