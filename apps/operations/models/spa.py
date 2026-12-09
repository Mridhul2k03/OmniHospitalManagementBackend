"""Spa and wellness models."""
from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property


class SpaService(TenantScopedModel):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='spa_services')
    category = models.CharField(max_length=100, default='Massage')
    name = models.CharField(max_length=200)
    duration_minutes = models.PositiveIntegerField(default=60)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.00'))])
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['category', 'name']


class SpaAppointment(TenantScopedModel):
    STATUS_CHOICES = [
        ('booked', 'Booked'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
        ('no_show', 'No Show'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='spa_appointments')
    service = models.ForeignKey(SpaService, on_delete=models.SET_NULL, null=True, blank=True, related_name='appointments')
    guest = models.ForeignKey('guests.GuestProfile', on_delete=models.SET_NULL, null=True, blank=True, related_name='spa_appointments')
    service_name = models.CharField(max_length=200)
    guest_name = models.CharField(max_length=200)
    room_number = models.CharField(max_length=20, blank=True)
    therapist_name = models.CharField(max_length=200, blank=True)
    scheduled_datetime = models.CharField(max_length=64)
    duration_minutes = models.PositiveIntegerField(default=60)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    billed_charge_event = models.ForeignKey(
        'billing.ChargeEvent', on_delete=models.SET_NULL, null=True, blank=True, related_name='spa_appointments'
    )
    billed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default='')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='booked', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
