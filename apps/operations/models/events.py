"""Durable operational event log (transactional outbox / reconnect replay & delivery tracking)."""
from django.db import models
from django.utils import timezone
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property


class OperationalEvent(TenantScopedModel):
    """
    Durable transactional outbox & event log for real-time operations, KOT/KDS,
    front office, notifications, and executive updates.
    """
    DELIVERY_STATUS_CHOICES = [
        ('PENDING', 'Pending Broadcast'),
        ('BROADCAST', 'Broadcast Sent'),
        ('DELIVERED', 'Acknowledged by Client'),
        ('FAILED', 'Delivery Failed (Retryable)'),
        ('DEAD_LETTER', 'Dead Letter (Max Retries Exceeded)'),
    ]

    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, null=True, blank=True, related_name='operational_events'
    )
    sequence_number = models.BigIntegerField(db_index=True)
    event_version = models.PositiveIntegerField(default=1)
    channel = models.CharField(max_length=64, db_index=True)
    event_type = models.CharField(max_length=64, db_index=True)
    entity_type = models.CharField(max_length=64, blank=True)
    entity_id = models.CharField(max_length=64, blank=True)
    idempotency_key = models.CharField(max_length=128, blank=True, default='', db_index=True)
    correlation_id = models.CharField(max_length=64, blank=True, default='')
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    payload = models.JSONField(default=dict)

    # Transactional outbox delivery tracking
    delivery_status = models.CharField(
        max_length=20, choices=DELIVERY_STATUS_CHOICES, default='PENDING', db_index=True
    )
    delivery_attempts = models.PositiveIntegerField(default=0)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    broadcast_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default='')

    class Meta(TenantScopedModel.Meta):
        ordering = ['sequence_number']
        unique_together = [('organization', 'sequence_number')]
        indexes = [
            models.Index(fields=['organization', 'channel', 'sequence_number']),
            models.Index(fields=['organization', 'property', 'sequence_number']),
            models.Index(fields=['organization', 'delivery_status', 'created_at']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['organization', 'idempotency_key'],
                condition=~models.Q(idempotency_key=''),
                name='uniq_ops_event_org_idempotency',
            ),
        ]

    def __str__(self):
        return f"[{self.sequence_number}] {self.event_type} ({self.channel}) [{self.delivery_status}]"
