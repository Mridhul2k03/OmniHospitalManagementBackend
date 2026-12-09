"""Kitchen Display System (KDS) and Kitchen Order Ticket (KOT) models."""
from django.db import models
from common.tenancy.models import TenantScopedModel
from apps.accounts.models import User


class KitchenStation(TenantScopedModel):
    """Kitchen stations for KOT routing."""
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='kitchen_stations',
    )
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    printer_ip = models.GenericIPAddressField(null=True, blank=True)
    printer_port = models.PositiveIntegerField(default=9100)

    class Meta(TenantScopedModel.Meta):
        ordering = ['display_order', 'name']
        unique_together = [('organization', 'code')]
        indexes = [
            models.Index(fields=['property', 'is_active']),
        ]

    def __str__(self):
        return self.name


class KOTTicket(TenantScopedModel):
    """Kitchen Order Ticket - routed to a specific kitchen station."""
    STATUS_CHOICES = [
        ('new', 'New'),
        ('acknowledged', 'Acknowledged'),
        ('preparing', 'Preparing'),
        ('ready', 'Ready for Pickup'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    PRIORITY_CHOICES = [
        ('normal', 'Normal'),
        ('high', 'High'),
        ('urgent', 'Urgent'),
        ('vip', 'VIP'),
    ]

    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='kot_tickets',
    )
    ticket_number = models.CharField(max_length=32, unique=True, db_index=True)
    order = models.ForeignKey('operations.DiningOrder', on_delete=models.CASCADE, related_name='kot_tickets')
    station = models.ForeignKey(KitchenStation, on_delete=models.PROTECT, related_name='kot_tickets')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='new', db_index=True)
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='normal')
    table_number = models.CharField(max_length=20)
    server_name = models.CharField(max_length=200)
    guest_count = models.PositiveIntegerField(default=1)
    special_instructions = models.TextField(blank=True)
    estimated_ready_time = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='acknowledged_kots')
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='completed_kots')
    completed_at = models.DateTimeField(null=True, blank=True)
    printed_count = models.PositiveIntegerField(default=0)
    last_printed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['station', 'status']),
            models.Index(fields=['order', 'station']),
            models.Index(fields=['property', 'status']),
        ]

    def __str__(self):
        return f"KOT {self.ticket_number} - {self.station.name} ({self.get_status_display()})"


class KOTItem(TenantScopedModel):
    """Individual items on a KOT ticket."""
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('preparing', 'Preparing'),
        ('ready', 'Ready'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    kot_ticket = models.ForeignKey(KOTTicket, on_delete=models.CASCADE, related_name='items')
    order_item = models.OneToOneField('operations.DiningOrderItem', on_delete=models.CASCADE, related_name='kot_item')
    quantity = models.PositiveIntegerField(default=1)
    special_instructions = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    prepared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['id']

    def __str__(self):
        return f"{self.kot_ticket.ticket_number} - {self.order_item.menu_item.name} ({self.get_status_display()})"
