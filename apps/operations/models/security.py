"""Security gate and cloakroom models."""
from django.db import models
from common.tenancy.models import TenantScopedModel
from apps.accounts.models import User
from apps.properties.models import Property


class SecurityGateLog(TenantScopedModel):
    STATUS_CHOICES = [
        ('inside', 'Inside'),
        ('exited', 'Exited'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='gate_logs')
    visitor_name = models.CharField(max_length=200)
    visitor_phone = models.CharField(max_length=32, blank=True, default='')
    purpose = models.CharField(max_length=100, default='Guest')
    host_or_destination = models.CharField(max_length=200, blank=True)
    entry_time = models.CharField(max_length=32)
    exit_time = models.CharField(max_length=32, blank=True)
    badge_number = models.CharField(max_length=64, db_index=True)
    vehicle_plate = models.CharField(max_length=32, blank=True)
    id_verified = models.BooleanField(default=False)
    notes = models.TextField(blank=True, default='')
    logged_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='logged_gate_entries')
    exited_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='exited_gate_entries')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='inside', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']


class CloakroomSection(TenantScopedModel):
    CATEGORY_CHOICES = [
        ('general', 'General'),
        ('vip', 'VIP'),
        ('cold_storage', 'Cold Storage'),
        ('oversized', 'Oversized'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='cloakroom_sections')
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=20)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default='general')
    description = models.TextField(blank=True, default='')

    class Meta(TenantScopedModel.Meta):
        ordering = ['code', 'name']
        constraints = [
            models.UniqueConstraint(fields=['property', 'code'], name='unique_cloakroom_section_per_property_code'),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class CloakroomSlot(TenantScopedModel):
    STATUS_CHOICES = [
        ('available', 'Available'),
        ('occupied', 'Occupied'),
        ('maintenance', 'Maintenance'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='cloakroom_slots')
    section = models.ForeignKey(CloakroomSection, on_delete=models.CASCADE, related_name='slots')
    slot_number = models.CharField(max_length=32)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='available', db_index=True)
    notes = models.TextField(blank=True, default='')

    class Meta(TenantScopedModel.Meta):
        ordering = ['slot_number']
        constraints = [
            models.UniqueConstraint(fields=['property', 'slot_number'], name='unique_cloakroom_slot_per_property_number'),
        ]

    def __str__(self):
        return f"{self.slot_number} ({self.status})"


class CloakroomTicket(TenantScopedModel):
    STATUS_CHOICES = [
        ('stored', 'Stored'),
        ('released', 'Released'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='cloakroom_tickets')
    slot = models.ForeignKey(CloakroomSlot, null=True, blank=True, on_delete=models.SET_NULL, related_name='tickets')
    ticket_number = models.CharField(max_length=32, unique=True, db_index=True)
    owner_name = models.CharField(max_length=200)
    room_number = models.CharField(max_length=20, blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    item_count = models.PositiveIntegerField(default=1)
    item_descriptions = models.TextField()
    storage_rack_location = models.CharField(max_length=200, blank=True)
    issued_at_display = models.CharField(max_length=64, blank=True)
    released_at_display = models.CharField(max_length=64, blank=True)
    received_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='received_cloakroom_tickets')
    released_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='released_cloakroom_tickets')
    notes = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='stored', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
