"""Events and banquet venue models."""
from decimal import Decimal
from django.db import models
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property


class BanquetVenue(TenantScopedModel):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='banquet_venues')
    name = models.CharField(max_length=200)
    capacity_cocktail = models.PositiveIntegerField(default=100)
    capacity_banquet = models.PositiveIntegerField(default=80)
    capacity_theatre = models.PositiveIntegerField(default=120)
    hourly_rate = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('500.00'))
    amenities = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['name']


class BanquetEvent(TenantScopedModel):
    STATUS_CHOICES = [
        ('inquiry', 'Inquiry'),
        ('confirmed', 'Confirmed'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='banquet_events')
    venue = models.ForeignKey(BanquetVenue, on_delete=models.SET_NULL, null=True, blank=True, related_name='events')
    venue_name = models.CharField(max_length=200, blank=True)
    title = models.CharField(max_length=300)
    client_name = models.CharField(max_length=200)
    client_contact = models.CharField(max_length=200, blank=True)
    start_date = models.CharField(max_length=64)
    end_date = models.CharField(max_length=64)
    attendee_count = models.PositiveIntegerField(default=50)
    event_type = models.CharField(max_length=100, default='Corporate Summit')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='confirmed', db_index=True)
    total_revenue = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    billed_charge_event = models.ForeignKey(
        'billing.ChargeEvent', on_delete=models.SET_NULL, null=True, blank=True, related_name='banquet_events'
    )
    billed_at = models.DateTimeField(null=True, blank=True)
    room_block_id = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True, default='')

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
