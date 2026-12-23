"""Maintenance and engineering work order models."""
from django.db import models
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property
from apps.accounts.models import User


class MaintenanceCategory(TenantScopedModel):
    """Maintenance categories (HVAC, Plumbing, Electrical, etc.)"""
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='maintenance_categories',
    )
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        verbose_name_plural = "Maintenance Categories"
        ordering = ['name']
        unique_together = [('organization', 'code')]

    def __str__(self):
        return self.name


class MaintenanceTicket(TenantScopedModel):
    """Maintenance work orders"""
    STATUS_CHOICES = [
        ('open', 'Open'),
        ('triaged', 'Triaged'),
        ('assigned', 'Assigned'),
        ('in_progress', 'In Progress'),
        ('on_hold', 'On Hold'),
        ('waiting_parts', 'Waiting for Parts'),
        ('waiting_vendor', 'Waiting for Vendor'),
        ('completed', 'Completed'),
        ('verified', 'Verified'),
        ('closed', 'Closed'),
        ('cancelled', 'Cancelled'),
    ]

    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('urgent', 'Urgent'),
        ('critical', 'Critical'),
        ('emergency', 'Emergency'),
    ]

    ticket_number = models.CharField(max_length=32, unique=True, db_index=True)
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='maintenance_tickets')
    room = models.ForeignKey('rooms.Room', on_delete=models.SET_NULL, null=True, blank=True, related_name='maintenance_tickets')
    area = models.CharField(max_length=200)
    title = models.CharField(max_length=300)
    description = models.TextField()
    category = models.ForeignKey(MaintenanceCategory, on_delete=models.PROTECT, related_name='tickets')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='medium', db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open', db_index=True)
    reported_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reported_maintenance')
    assigned_to = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assigned_maintenance',
        limit_choices_to={'role__in': ['MAINTENANCE', 'ENGINEERING']}
    )
    vendor = models.CharField(max_length=200, blank=True)
    vendor_contact = models.CharField(max_length=200, blank=True)
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    actual_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    scheduled_start = models.DateTimeField(null=True, blank=True)
    scheduled_end = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)
    blocks_room = models.BooleanField(default=False)
    room_status_before = models.CharField(max_length=32, blank=True, default='')
    preventive = models.BooleanField(default=False)
    recurrence_rule = models.JSONField(default=dict, blank=True)
    related_asset = models.CharField(max_length=200, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-priority', '-created_at']
        indexes = [
            models.Index(fields=['property', 'status']),
            models.Index(fields=['room', 'status']),
            models.Index(fields=['assigned_to', 'status']),
            models.Index(fields=['priority', 'status']),
        ]

    def __str__(self):
        return f"MAINT-{self.ticket_number}: {self.title} ({self.get_status_display()})"


class MaintenanceLog(TenantScopedModel):
    """Progress logs for maintenance tickets"""
    ticket = models.ForeignKey(MaintenanceTicket, on_delete=models.CASCADE, related_name='logs')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=100)
    old_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)
    notes = models.TextField(blank=True)
    time_spent_minutes = models.PositiveIntegerField(default=0)
    parts_used = models.JSONField(default=list, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']

    def __str__(self):
        return f"Log for {self.ticket.ticket_number} - {self.action}"
