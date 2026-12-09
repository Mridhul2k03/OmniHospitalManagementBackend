"""OTA channel distribution and room mapping models."""
from decimal import Decimal
from django.db import models
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property


class OTAChannel(TenantScopedModel):
    STATUS_CHOICES = [
        ('configured', 'Configured (Local)'),
        ('active', 'Active'),
        ('paused', 'Paused'),
        ('inactive', 'Inactive'),
        ('synced', 'Synced'),
        ('disconnected', 'Disconnected'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='ota_channels')
    channel_name = models.CharField(max_length=100)
    provider_code = models.SlugField(max_length=64, blank=True, default='')
    is_enabled = models.BooleanField(default=True)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='configured')
    last_sync_at = models.CharField(max_length=64, blank=True)
    synced_room_types_count = models.PositiveIntegerField(default=0)
    pending_errors_count = models.PositiveIntegerField(default=0)
    configuration_notes = models.TextField(blank=True, default='')

    class Meta(TenantScopedModel.Meta):
        ordering = ['channel_name']


class ChannelMapping(TenantScopedModel):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='channel_mappings')
    channel = models.ForeignKey(OTAChannel, on_delete=models.CASCADE, related_name='mappings')
    pms_room_type_id = models.CharField(max_length=64)
    pms_name = models.CharField(max_length=200)
    ota_room_code = models.CharField(max_length=64)
    pms_rate_plan_id = models.CharField(max_length=64, blank=True, default='')
    ota_rate_code = models.CharField(max_length=64, blank=True, default='')
    rate_multiplier = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('1.00'))
    status = models.CharField(max_length=24, default='active')

    class Meta(TenantScopedModel.Meta):
        ordering = ['id']
