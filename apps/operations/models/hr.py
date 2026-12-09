"""Staff attendance and HR shift models."""
from django.db import models
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property
from apps.accounts.models import User


class StaffAttendance(TenantScopedModel):
    STATUS_CHOICES = [
        ('on_duty', 'On Duty'),
        ('break', 'On Break'),
        ('off_duty', 'Off Duty'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='staff_attendance')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='attendance_records')
    name = models.CharField(max_length=200)
    department = models.CharField(max_length=100)
    role = models.CharField(max_length=100)
    shift = models.CharField(max_length=100, default='Morning (07:00 - 15:30)')
    attendance_date = models.DateField(null=True, blank=True)
    clock_in_time = models.CharField(max_length=32, blank=True)
    clock_out_time = models.CharField(max_length=32, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='off_duty', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['name']
        indexes = [
            models.Index(fields=['property', 'department', 'status']),
            models.Index(fields=['user', 'attendance_date']),
        ]
