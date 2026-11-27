"""
Persistent Operations Models for Restaurant POS, KOT/KDS, Housekeeping, Maintenance, Transport, and other operations.
All models inherit from TenantScopedModel for multi-tenant isolation.
"""
import uuid
from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property
from apps.accounts.models import User
from apps.guests.models import GuestProfile


# ──────────────────────────────────────────────────────────────────────────────
# Restaurant POS Models
# ──────────────────────────────────────────────────────────────────────────────

class DiningSection(TenantScopedModel):
    """Dining area sections (e.g., Terrace Dining, Main Dining Hall, Rooftop Bar)"""
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['display_order', 'name']
        unique_together = [('organization', 'code')]

    def __str__(self):
        return f"{self.name} ({self.code})"


class DiningTable(TenantScopedModel):
    """Physical dining tables"""
    STATUS_CHOICES = [
        ('available', 'Available'),
        ('occupied', 'Occupied'),
        ('reserved', 'Reserved'),
        ('billing', 'Billing'),
        ('cleaning', 'Cleaning'),
        ('maintenance', 'Maintenance'),
        ('closed', 'Closed'),
    ]

    table_number = models.CharField(max_length=20)  # e.g., "T-01", "B-01"
    section = models.ForeignKey(DiningSection, on_delete=models.PROTECT, related_name='tables')
    capacity = models.PositiveIntegerField(default=4, validators=[MinValueValidator(1), MaxValueValidator(50)])
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='available')
    current_server = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assigned_tables', limit_choices_to={'role': 'RESTAURANT_POS'}
    )
    position_x = models.FloatField(null=True, blank=True)  # For floor plan visualization
    position_y = models.FloatField(null=True, blank=True)
    shape = models.CharField(max_length=20, default='rectangle')  # rectangle, round, square
    width = models.FloatField(default=1.0)  # Relative units for floor plan
    height = models.FloatField(default=1.0)
    notes = models.TextField(blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['section__display_order', 'table_number']
        unique_together = [('organization', 'table_number')]
        indexes = [
            models.Index(fields=['section', 'status']),
        ]

    def __str__(self):
        return f"{self.table_number} ({self.section.name}) - {self.get_status_display()}"


class MenuCategory(TenantScopedModel):
    """Menu categories (Mains, Starters, Desserts, Cocktails, etc.)"""
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    image = models.URLField(max_length=500, blank=True, default='')

    class Meta(TenantScopedModel.Meta):
        verbose_name_plural = "Menu Categories"
        ordering = ['display_order', 'name']
        unique_together = [('organization', 'code')]

    def __str__(self):
        return self.name


class MenuItem(TenantScopedModel):
    """Menu items with pricing and kitchen station routing"""
    STATION_CHOICES = [
        ('grill', 'Grill'),
        ('pantry', 'Pantry / Cold'),
        ('pastry', 'Pastry / Desserts'),
        ('bar', 'Bar'),
        ('fryer', 'Fryer'),
        ('oven', 'Oven'),
        ('salad', 'Salad Station'),
        ('other', 'Other'),
    ]

    name = models.CharField(max_length=200)
    code = models.SlugField(max_length=64)
    category = models.ForeignKey(MenuCategory, on_delete=models.PROTECT, related_name='items')
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    station = models.CharField(max_length=20, choices=STATION_CHOICES, default='grill')
    is_available = models.BooleanField(default=True)
    is_vegetarian = models.BooleanField(default=False)
    is_vegan = models.BooleanField(default=False)
    is_gluten_free = models.BooleanField(default=False)
    allergens = models.JSONField(default=list, blank=True)  # List of allergen codes
    preparation_time_minutes = models.PositiveIntegerField(default=15)
    display_order = models.PositiveIntegerField(default=0)
    image = models.URLField(max_length=500, blank=True, default='')
    nutritional_info = models.JSONField(default=dict, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['category__display_order', 'display_order', 'name']
        unique_together = [('organization', 'code')]
        indexes = [
            models.Index(fields=['category', 'is_available']),
            models.Index(fields=['station', 'is_available']),
        ]

    def __str__(self):
        return f"{self.name} (${self.price}) - {self.get_station_display()}"


class DiningOrder(TenantScopedModel):
    """Dining orders linked to tables and folios"""
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('sent', 'Sent to Kitchen'),
        ('preparing', 'Preparing'),
        ('ready', 'Ready for Service'),
        ('served', 'Served'),
        ('billing', 'Billing'),
        ('paid', 'Paid'),
        ('cancelled', 'Cancelled'),
        ('void', 'Void'),
    ]

    order_number = models.CharField(max_length=32, unique=True, db_index=True)
    table = models.ForeignKey(DiningTable, on_delete=models.PROTECT, related_name='orders')
    guest_count = models.PositiveIntegerField(default=1)
    server = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='served_orders')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', db_index=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    service_charge = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    special_instructions = models.TextField(blank=True)
    guest_name = models.CharField(max_length=200, blank=True)
    guest_room = models.CharField(max_length=20, blank=True)  # For room charges
    folio = models.ForeignKey('billing.Folio', on_delete=models.SET_NULL, null=True, blank=True, related_name='dining_orders')
    sent_to_kitchen_at = models.DateTimeField(null=True, blank=True)
    served_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['table', 'status']),
            models.Index(fields=['server', 'status']),
            models.Index(fields=['folio']),
        ]

    def __str__(self):
        return f"Order {self.order_number} - Table {self.table.table_number} ({self.get_status_display()})"

    def calculate_totals(self):
        """Recalculate order totals from items"""
        items = self.items.all()
        self.subtotal = sum((item.total_price for item in items), Decimal('0.00'))
        # Tax/service charge calculation would be based on property settings
        self.total_amount = self.subtotal + self.tax_amount + self.service_charge - self.discount_amount
        self.save(update_fields=['subtotal', 'total_amount', 'updated_at'])


class DiningOrderItem(TenantScopedModel):
    """Individual items within a dining order"""
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('sent', 'Sent to Kitchen'),
        ('preparing', 'Preparing'),
        ('ready', 'Ready'),
        ('served', 'Served'),
        ('cancelled', 'Cancelled'),
        ('void', 'Void'),
    ]

    order = models.ForeignKey(DiningOrder, on_delete=models.CASCADE, related_name='items')
    menu_item = models.ForeignKey(MenuItem, on_delete=models.PROTECT, related_name='order_items')
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)  # Price at time of order
    special_instructions = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    station = models.CharField(max_length=20, choices=MenuItem.STATION_CHOICES)  # Copied from menu item at order time
    kot_ticket = models.ForeignKey('KOTTicket', on_delete=models.SET_NULL, null=True, blank=True, related_name='order_items')
    prepared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='prepared_items')
    prepared_at = models.DateTimeField(null=True, blank=True)
    served_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['id']

    @property
    def total_price(self):
        return self.unit_price * self.quantity

    def __str__(self):
        return f"{self.quantity}x {self.menu_item.name} (${self.total_price})"


# ──────────────────────────────────────────────────────────────────────────────
# KOT (Kitchen Order Ticket) / KDS Models
# ──────────────────────────────────────────────────────────────────────────────

class KitchenStation(TenantScopedModel):
    """Kitchen stations for KOT routing"""
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    printer_ip = models.GenericIPAddressField(null=True, blank=True)  # For thermal printer
    printer_port = models.PositiveIntegerField(default=9100)

    class Meta(TenantScopedModel.Meta):
        ordering = ['display_order', 'name']
        unique_together = [('organization', 'code')]

    def __str__(self):
        return self.name


class KOTTicket(TenantScopedModel):
    """Kitchen Order Ticket - sent to specific station"""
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

    ticket_number = models.CharField(max_length=32, unique=True, db_index=True)
    order = models.ForeignKey(DiningOrder, on_delete=models.CASCADE, related_name='kot_tickets')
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
        ]

    def __str__(self):
        return f"KOT {self.ticket_number} - {self.station.name} ({self.get_status_display()})"


class KOTItem(TenantScopedModel):
    """Individual items on a KOT ticket"""
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('preparing', 'Preparing'),
        ('ready', 'Ready'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    kot_ticket = models.ForeignKey(KOTTicket, on_delete=models.CASCADE, related_name='items')
    order_item = models.OneToOneField(DiningOrderItem, on_delete=models.CASCADE, related_name='kot_item')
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


# ──────────────────────────────────────────────────────────────────────────────
# Housekeeping Models
# ──────────────────────────────────────────────────────────────────────────────

class HousekeepingTaskType(TenantScopedModel):
    """Types of housekeeping tasks"""
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    estimated_duration_minutes = models.PositiveIntegerField(default=30)
    checklist_template = models.JSONField(default=list, blank=True)  # Standard checklist items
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
    checklist = models.JSONField(default=list)  # List of {id, task, completed, notes}
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    inspected_at = models.DateTimeField(null=True, blank=True)
    inspection_notes = models.TextField(blank=True)
    inspection_score = models.PositiveIntegerField(null=True, blank=True)  # 0-100
    time_spent_minutes = models.PositiveIntegerField(default=0)
    room_status_before = models.CharField(max_length=32, blank=True)  # Room status when task started
    room_status_after = models.CharField(max_length=32, blank=True)  # Room status when task completed

    class Meta(TenantScopedModel.Meta):
        ordering = ['-priority', '-created_at']
        indexes = [
            models.Index(fields=['room', 'status']),
            models.Index(fields=['assigned_to', 'status']),
            models.Index(fields=['status', 'priority']),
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

    item_id = models.CharField(max_length=32, unique=True, db_index=True)
    description = models.TextField()
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='other')
    location_found = models.CharField(max_length=200)
    room = models.ForeignKey('rooms.Room', on_delete=models.SET_NULL, null=True, blank=True, related_name='lost_found_items')
    found_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='found_items')
    found_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='found', db_index=True)
    guest_name = models.CharField(max_length=200, blank=True)  # If known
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
        ]

    def __str__(self):
        return f"LF-{self.item_id}: {self.description[:50]} ({self.get_status_display()})"


# ──────────────────────────────────────────────────────────────────────────────
# Maintenance Models
# ──────────────────────────────────────────────────────────────────────────────

class MaintenanceCategory(TenantScopedModel):
    """Maintenance categories (HVAC, Plumbing, Electrical, etc.)"""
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
        ('critical', 'Critical'),
        ('emergency', 'Emergency'),
    ]

    ticket_number = models.CharField(max_length=32, unique=True, db_index=True)
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='maintenance_tickets')
    room = models.ForeignKey('rooms.Room', on_delete=models.SET_NULL, null=True, blank=True, related_name='maintenance_tickets')
    area = models.CharField(max_length=200)  # e.g., "Guest Room", "Palm Court Kitchen"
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
    vendor = models.CharField(max_length=200, blank=True)  # External vendor if applicable
    vendor_contact = models.CharField(max_length=200, blank=True)
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    actual_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    scheduled_start = models.DateTimeField(null=True, blank=True)
    scheduled_end = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)
    preventive = models.BooleanField(default=False)  # Preventive vs reactive maintenance
    recurrence_rule = models.JSONField(default=dict, blank=True)  # For recurring preventive maintenance
    related_asset = models.CharField(max_length=200, blank=True)  # Equipment/asset tag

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
    action = models.CharField(max_length=100)  # e.g., "Status changed", "Note added", "Part ordered"
    old_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)
    notes = models.TextField(blank=True)
    time_spent_minutes = models.PositiveIntegerField(default=0)
    parts_used = models.JSONField(default=list, blank=True)  # [{part_id, name, quantity, cost}]

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']

    def __str__(self):
        return f"Log for {self.ticket.ticket_number} - {self.action}"


# ──────────────────────────────────────────────────────────────────────────────
# Transport Models
# ──────────────────────────────────────────────────────────────────────────────

class TransportVehicle(TenantScopedModel):
    """Transport vehicles"""
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('maintenance', 'Under Maintenance'),
        ('out_of_service', 'Out of Service'),
        ('retired', 'Retired'),
    ]

    CATEGORY_CHOICES = [
        ('sedan', 'Sedan'),
        ('suv', 'SUV'),
        ('van', 'Van / Minibus'),
        ('bus', 'Bus'),
        ('limousine', 'Limousine'),
        ('golf_cart', 'Golf Cart / Buggy'),
        ('other', 'Other'),
    ]

    name = models.CharField(max_length=200)
    license_plate = models.CharField(max_length=32, unique=True, db_index=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='sedan')
    capacity = models.PositiveIntegerField(default=4, validators=[MinValueValidator(1)])
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    make = models.CharField(max_length=100, blank=True)
    model = models.CharField(max_length=100, blank=True)
    year = models.PositiveIntegerField(null=True, blank=True)
    color = models.CharField(max_length=50, blank=True)
    vin = models.CharField(max_length=50, blank=True)
    insurance_expiry = models.DateField(null=True, blank=True)
    registration_expiry = models.DateField(null=True, blank=True)
    last_service_date = models.DateField(null=True, blank=True)
    next_service_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    features = models.JSONField(default=list, blank=True)  # e.g., ["WiFi", "Child Seat", "Wheelchair Accessible"]

    class Meta(TenantScopedModel.Meta):
        ordering = ['name']
        unique_together = [('organization', 'license_plate')]

    def __str__(self):
        return f"{self.name} ({self.license_plate})"


class Driver(TenantScopedModel):
    """Transport drivers"""
    STATUS_CHOICES = [
        ('on_duty', 'On Duty'),
        ('off_duty', 'Off Duty'),
        ('on_break', 'On Break'),
        ('unavailable', 'Unavailable'),
        ('terminated', 'Terminated'),
    ]

    LICENSE_TYPES = [
        ('B', 'Standard (Car)'),
        ('C1', 'Medium Vehicle'),
        ('D', 'Bus'),
        ('D1', 'Minibus'),
    ]

    employee = models.OneToOneField(User, on_delete=models.CASCADE, related_name='driver_profile')
    license_number = models.CharField(max_length=50, unique=True)
    license_type = models.CharField(max_length=10, choices=LICENSE_TYPES, default='B')
    license_expiry = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='off_duty')
    phone = models.CharField(max_length=32, blank=True)
    emergency_contact = models.CharField(max_length=200, blank=True)
    emergency_phone = models.CharField(max_length=32, blank=True)
    hire_date = models.DateField(null=True, blank=True)
    last_medical_check = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    assigned_vehicle = models.ForeignKey(TransportVehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_drivers')

    class Meta(TenantScopedModel.Meta):
        ordering = ['employee__first_name', 'employee__last_name']

    def __str__(self):
        return f"{self.employee.full_name} ({self.get_status_display()})"


class TransportTrip(TenantScopedModel):
    """Guest transport trips"""
    STATUS_CHOICES = [
        ('requested', 'Requested'),
        ('quoted', 'Quoted'),
        ('assigned', 'Assigned'),
        ('en_route_pickup', 'En Route to Pickup'),
        ('arrived_pickup', 'Arrived at Pickup'),
        ('in_transit', 'In Transit'),
        ('arrived_dropoff', 'Arrived at Dropoff'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
        ('no_show', 'Guest No-Show'),
    ]

    trip_number = models.CharField(max_length=32, unique=True, db_index=True)
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='transport_trips')
    guest = models.ForeignKey(GuestProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='transport_trips')
    guest_name = models.CharField(max_length=200)
    room_number = models.CharField(max_length=20, blank=True)
    pickup_location = models.CharField(max_length=300)
    dropoff_location = models.CharField(max_length=300)
    pickup_time = models.DateTimeField()
    estimated_dropoff_time = models.DateTimeField(null=True, blank=True)
    passenger_count = models.PositiveIntegerField(default=1)
    flight_number = models.CharField(max_length=20, blank=True)
    flight_time = models.DateTimeField(null=True, blank=True)  # For airport transfers
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='requested', db_index=True)
    vehicle = models.ForeignKey(TransportVehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name='trips')
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='trips')
    special_requirements = models.TextField(blank=True)  # Wheelchair, child seat, etc.
    notes = models.TextField(blank=True)
    actual_pickup_time = models.DateTimeField(null=True, blank=True)
    actual_dropoff_time = models.DateTimeField(null=True, blank=True)
    fare = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    payment_method = models.CharField(max_length=32, blank=True)
    guest_rating = models.PositiveIntegerField(null=True, blank=True)  # 1-5
    guest_feedback = models.TextField(blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-pickup_time']
        indexes = [
            models.Index(fields=['property', 'status']),
            models.Index(fields=['driver', 'status']),
            models.Index(fields=['vehicle', 'status']),
            models.Index(fields=['pickup_time', 'status']),
        ]

    def __str__(self):
        return f"Trip {self.trip_number}: {self.pickup_location} → {self.dropoff_location} ({self.get_status_display()})"



# ──────────────────────────────────────────────────────────────────────────────
# Inventory & Procurement Models
# ──────────────────────────────────────────────────────────────────────────────

class StockCategory(TenantScopedModel):
    """Inventory categories (Bar Spirits, Guest Amenities, Linens, F&B Provisions, etc.)"""
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=32)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        verbose_name_plural = "Stock Categories"
        ordering = ['name']
        unique_together = [('organization', 'code')]

    def __str__(self):
        return self.name


class StockItem(TenantScopedModel):
    """Inventory stock items scoped by organization and property"""
    STATUS_CHOICES = [
        ('optimal', 'Optimal'),
        ('low_stock', 'Low Stock'),
        ('reorder_required', 'Reorder Required'),
        ('out_of_stock', 'Out of Stock'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='stock_items')
    sku = models.CharField(max_length=64, db_index=True)
    name = models.CharField(max_length=200)
    category = models.ForeignKey(StockCategory, on_delete=models.PROTECT, related_name='items')
    unit = models.CharField(max_length=50, default='Units')
    current_stock = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'), validators=[MinValueValidator(Decimal('0.00'))])
    reorder_point = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('10.00'), validators=[MinValueValidator(Decimal('0.00'))])
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'), validators=[MinValueValidator(Decimal('0.00'))])
    store_location = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='optimal', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['name']
        unique_together = [('organization', 'sku')]
        indexes = [
            models.Index(fields=['property', 'status']),
            models.Index(fields=['category', 'status']),
        ]

    def sync_status(self):
        if self.current_stock <= Decimal('0.00'):
            self.status = 'out_of_stock'
        elif self.current_stock <= (self.reorder_point * Decimal('0.5')):
            self.status = 'reorder_required'
        elif self.current_stock <= self.reorder_point:
            self.status = 'low_stock'
        else:
            self.status = 'optimal'

    def __str__(self):
        return f"{self.name} ({self.current_stock} {self.unit})"


class StockMovement(TenantScopedModel):
    """Auditable stock movement ledger (IN / OUT / ADJUSTMENT)"""
    MOVEMENT_TYPES = [
        ('IN', 'Stock In / Receipt'),
        ('OUT', 'Stock Out / Issue'),
        ('ADJUSTMENT', 'Audit Adjustment'),
    ]

    stock_item = models.ForeignKey(StockItem, on_delete=models.CASCADE, related_name='movements')
    movement_type = models.CharField(max_length=16, choices=MOVEMENT_TYPES, db_index=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=300, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['stock_item', 'movement_type']),
        ]

    def __str__(self):
        return f"{self.movement_type} {self.quantity} of {self.stock_item.name}"


class PurchaseOrder(TenantScopedModel):
    """Procurement purchase orders"""
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('dispatched', 'Dispatched'),
        ('delivered', 'Delivered'),
        ('received', 'Received'),
        ('cancelled', 'Cancelled'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='purchase_orders')
    po_number = models.CharField(max_length=32, unique=True, db_index=True)
    supplier_name = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='dispatched', db_index=True)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    ordered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='purchase_orders')
    expected_date = models.DateField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['property', 'status']),
        ]

    def __str__(self):
        return f"{self.po_number} ({self.get_status_display()})"


class PurchaseOrderItem(TenantScopedModel):
    """Line items within a purchase order"""
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='items')
    stock_item = models.ForeignKey(StockItem, on_delete=models.PROTECT, related_name='po_items')
    quantity = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    class Meta(TenantScopedModel.Meta):
        ordering = ['id']

    def __str__(self):
        return f"{self.purchase_order.po_number}: {self.quantity} x {self.stock_item.name}"


# ──────────────────────────────────────────────────────────────────────────────
# Spa & Wellness Models
# ──────────────────────────────────────────────────────────────────────────────

class SpaService(TenantScopedModel):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='spa_services')
    category = models.CharField(max_length=100, default='Massage')
    name = models.CharField(max_length=200)
    duration_minutes = models.PositiveIntegerField(default=60)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.00'))])
    description = models.TextField(blank=True)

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
    service_name = models.CharField(max_length=200)
    guest_name = models.CharField(max_length=200)
    room_number = models.CharField(max_length=20, blank=True)
    therapist_name = models.CharField(max_length=200, blank=True)
    scheduled_datetime = models.CharField(max_length=64)
    duration_minutes = models.PositiveIntegerField(default=60)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='booked', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']


# ──────────────────────────────────────────────────────────────────────────────
# Security Gate & Cloakroom Models
# ──────────────────────────────────────────────────────────────────────────────

class SecurityGateLog(TenantScopedModel):
    STATUS_CHOICES = [
        ('inside', 'Inside'),
        ('exited', 'Exited'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='gate_logs')
    visitor_name = models.CharField(max_length=200)
    purpose = models.CharField(max_length=100, default='Guest')
    host_or_destination = models.CharField(max_length=200, blank=True)
    entry_time = models.CharField(max_length=32)
    exit_time = models.CharField(max_length=32, blank=True)
    badge_number = models.CharField(max_length=64, db_index=True)
    vehicle_plate = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='inside', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']


class CloakroomTicket(TenantScopedModel):
    STATUS_CHOICES = [
        ('stored', 'Stored'),
        ('released', 'Released'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='cloakroom_tickets')
    ticket_number = models.CharField(max_length=32, unique=True, db_index=True)
    owner_name = models.CharField(max_length=200)
    room_number = models.CharField(max_length=20, blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    item_count = models.PositiveIntegerField(default=1)
    item_descriptions = models.TextField()
    storage_rack_location = models.CharField(max_length=200, blank=True)
    issued_at_display = models.CharField(max_length=64, blank=True)
    released_at_display = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='stored', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']


# ──────────────────────────────────────────────────────────────────────────────
# Events & Banquets Models
# ──────────────────────────────────────────────────────────────────────────────

class BanquetVenue(TenantScopedModel):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='banquet_venues')
    name = models.CharField(max_length=200)
    capacity_cocktail = models.PositiveIntegerField(default=100)
    capacity_banquet = models.PositiveIntegerField(default=80)
    capacity_theatre = models.PositiveIntegerField(default=120)
    hourly_rate = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('500.00'))
    amenities = models.JSONField(default=list, blank=True)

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
    room_block_id = models.CharField(max_length=100, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']


# ──────────────────────────────────────────────────────────────────────────────
# OTA Channels & HR Staff Attendance Models
# ──────────────────────────────────────────────────────────────────────────────

class OTAChannel(TenantScopedModel):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='ota_channels')
    channel_name = models.CharField(max_length=100)
    status = models.CharField(max_length=32, default='synced')
    last_sync_at = models.CharField(max_length=64, blank=True)
    synced_room_types_count = models.PositiveIntegerField(default=0)
    pending_errors_count = models.PositiveIntegerField(default=0)

    class Meta(TenantScopedModel.Meta):
        ordering = ['channel_name']


class ChannelMapping(TenantScopedModel):
    channel = models.ForeignKey(OTAChannel, on_delete=models.CASCADE, related_name='mappings')
    pms_room_type_id = models.CharField(max_length=64)
    pms_name = models.CharField(max_length=200)
    ota_room_code = models.CharField(max_length=64)
    rate_multiplier = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('1.00'))
    status = models.CharField(max_length=24, default='active')

    class Meta(TenantScopedModel.Meta):
        ordering = ['id']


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
    clock_in_time = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='off_duty', db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['name']


# ──────────────────────────────────────────────────────────────────────────────
# Durable Operational Event Log (Transactional Outbox / Reconnect Replay)
# ──────────────────────────────────────────────────────────────────────────────

class OperationalEvent(TenantScopedModel):
    """Durable event log for real-time KOT/KDS & operations state recovery."""
    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='operational_events')
    sequence_number = models.BigIntegerField(db_index=True)
    channel = models.CharField(max_length=64, db_index=True)
    event_type = models.CharField(max_length=64, db_index=True)
    entity_type = models.CharField(max_length=64, blank=True)
    entity_id = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict)

    class Meta(TenantScopedModel.Meta):
        ordering = ['sequence_number']
        unique_together = [('organization', 'sequence_number')]
        indexes = [
            models.Index(fields=['organization', 'channel', 'sequence_number']),
        ]

    def __str__(self):
        return f"[{self.sequence_number}] {self.event_type} ({self.channel})"
