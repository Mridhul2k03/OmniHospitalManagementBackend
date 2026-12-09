"""Housekeeping and Lost & Found models."""
from django.db import models
from common.tenancy.models import TenantScopedModel
from apps.accounts.models import User


class HousekeepingTaskType(TenantScopedModel):
    """Types of housekeeping tasks"""
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='housekeeping_task_types',
    )
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    estimated_duration_minutes = models.PositiveIntegerField(default=30)
    checklist_template = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        verbose_name_plural = "Housekeeping Task Types"
        ordering = ['name']
        unique_together = [('organization', 'code')]

    def __str__(self):
        return self.name


class HousekeepingTask(TenantScopedModel):
    """Housekeeping tasks assigned to rooms"""
    STATUS_CHOICES = [
        ('dirty', 'Dirty / Needs Cleaning'),
        ('assigned', 'Assigned'),
        ('cleaning_started', 'Cleaning Started'),
        ('cleaning_completed', 'Cleaning Completed'),
        ('inspection', 'Under Inspection'),
        ('inspected_passed', 'Inspected - Passed'),
        ('inspected_failed', 'Inspected - Failed'),
        ('ready', 'Ready for Guest'),
        ('turndown', 'Turndown Service'),
        ('deep_clean', 'Deep Clean'),
    ]

    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('urgent', 'Urgent'),
    ]

    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='housekeeping_tasks',
    )
    room = models.ForeignKey('rooms.Room', on_delete=models.CASCADE, related_name='housekeeping_tasks')
    task_type = models.ForeignKey(HousekeepingTaskType, on_delete=models.PROTECT, related_name='tasks')
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='dirty', db_index=True)
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='medium')
    assigned_to = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assigned_hk_tasks',
        limit_choices_to={'role__in': ['HOUSEKEEPING', 'HOUSEKEEPING_SUPERVISOR']}
    )
    inspected_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='inspected_hk_tasks',
        limit_choices_to={'role__in': ['HOUSEKEEPING_SUPERVISOR', 'FRONT_DESK']}
    )
    checklist = models.JSONField(default=list)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    inspected_at = models.DateTimeField(null=True, blank=True)
    inspection_notes = models.TextField(blank=True)
    inspection_score = models.PositiveIntegerField(null=True, blank=True)
    time_spent_minutes = models.PositiveIntegerField(default=0)
    room_status_before = models.CharField(max_length=32, blank=True)
    room_status_after = models.CharField(max_length=32, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-priority', '-created_at']
        indexes = [
            models.Index(fields=['room', 'status']),
            models.Index(fields=['assigned_to', 'status']),
            models.Index(fields=['status', 'priority']),
            models.Index(fields=['property', 'status']),
        ]

    def __str__(self):
        return f"HK-{self.room.room_number} - {self.task_type.name} ({self.get_status_display()})"


class LostAndFoundItem(TenantScopedModel):
    """Lost and found items"""
    STATUS_CHOICES = [
        ('found', 'Found / Stored'),
        ('claimed', 'Claimed'),
        ('returned', 'Returned to Guest'),
        ('shipped', 'Shipped to Guest'),
        ('donated', 'Donated'),
        ('disposed', 'Disposed'),
    ]

    CATEGORY_CHOICES = [
        ('electronics', 'Electronics'),
        ('jewelry', 'Jewelry / Valuables'),
        ('clothing', 'Clothing / Accessories'),
        ('documents', 'Documents / IDs'),
        ('luggage', 'Luggage / Bags'),
        ('toiletries', 'Toiletries / Personal Care'),
        ('medications', 'Medications'),
        ('other', 'Other'),
    ]

    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='lost_found_items',
    )
    item_id = models.CharField(max_length=32, unique=True, db_index=True)
    description = models.TextField()
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='other')
    location_found = models.CharField(max_length=200)
    room = models.ForeignKey('rooms.Room', on_delete=models.SET_NULL, null=True, blank=True, related_name='lost_found_items')
    found_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='found_items')
    found_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='found', db_index=True)
    guest_name = models.CharField(max_length=200, blank=True)
    guest_contact = models.CharField(max_length=200, blank=True)
    claimed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='claimed_items')
    claimed_at = models.DateTimeField(null=True, blank=True)
    claimed_guest_name = models.CharField(max_length=200, blank=True)
    claimed_guest_contact = models.CharField(max_length=200, blank=True)
    verified_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='verified_lost_items')
    storage_location = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    estimated_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-found_at']
        indexes = [
            models.Index(fields=['status', 'category']),
            models.Index(fields=['room', 'status']),
            models.Index(fields=['property', 'status']),
        ]

    def __str__(self):
        return f"LF-{self.item_id}: {self.description[:50]} ({self.get_status_display()})"
