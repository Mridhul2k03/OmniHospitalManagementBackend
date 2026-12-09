"""Restaurant POS domain models."""
from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from common.finance import quantize_money
from common.tenancy.models import TenantScopedModel
from apps.accounts.models import User


class DiningSection(TenantScopedModel):
    """Dining area sections (e.g., Terrace Dining, Main Dining Hall, Rooftop Bar)"""
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='dining_sections',
    )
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

    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='dining_tables',
    )

    table_number = models.CharField(max_length=20)
    section = models.ForeignKey(DiningSection, on_delete=models.PROTECT, related_name='tables')
    capacity = models.PositiveIntegerField(default=4, validators=[MinValueValidator(1), MaxValueValidator(50)])
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='available')
    current_server = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assigned_tables', limit_choices_to={'role': 'RESTAURANT_POS'}
    )
    position_x = models.FloatField(null=True, blank=True)
    position_y = models.FloatField(null=True, blank=True)
    shape = models.CharField(max_length=20, default='rectangle')
    width = models.FloatField(default=1.0)
    height = models.FloatField(default=1.0)
    notes = models.TextField(blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['section__display_order', 'table_number']
        unique_together = [('organization', 'table_number')]
        indexes = [
            models.Index(fields=['section', 'status']),
            models.Index(fields=['property', 'status']),
        ]

    def __str__(self):
        return f"{self.table_number} ({self.section.name}) - {self.get_status_display()}"


class MenuCategory(TenantScopedModel):
    """Menu categories (Mains, Starters, Desserts, Cocktails, etc.)"""
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='menu_categories',
    )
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

    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='menu_items',
    )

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
    allergens = models.JSONField(default=list, blank=True)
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

    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='dining_orders',
    )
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
    guest_room = models.CharField(max_length=20, blank=True)
    folio = models.ForeignKey('billing.Folio', on_delete=models.SET_NULL, null=True, blank=True, related_name='dining_orders')
    billed_charge_event = models.ForeignKey(
        'billing.ChargeEvent',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='dining_orders',
    )
    payment_method = models.CharField(max_length=32, blank=True, default='')
    billed_at = models.DateTimeField(null=True, blank=True)
    sent_to_kitchen_at = models.DateTimeField(null=True, blank=True)
    served_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['table', 'status']),
            models.Index(fields=['server', 'status']),
            models.Index(fields=['folio']),
            models.Index(fields=['property', 'status']),
        ]

    def __str__(self):
        return f"Order {self.order_number} - Table {self.table.table_number} ({self.get_status_display()})"

    def calculate_totals(self):
        """Recalculate order totals from non-cancelled/non-void items using currency quantization."""
        currency = self.folio.currency if self.folio_id and self.folio else 'USD'
        items = self.items.exclude(status__in=['cancelled', 'void'])
        self.subtotal = quantize_money(sum((item.total_price for item in items), Decimal('0.00')), currency)
        self.tax_amount = quantize_money(self.tax_amount, currency)
        self.service_charge = quantize_money(self.service_charge, currency)
        self.discount_amount = quantize_money(self.discount_amount, currency)
        raw_total = self.subtotal + self.tax_amount + self.service_charge - self.discount_amount
        self.total_amount = max(Decimal('0.00'), quantize_money(raw_total, currency))
        self.save(update_fields=['subtotal', 'tax_amount', 'service_charge', 'discount_amount', 'total_amount', 'updated_at'])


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
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    special_instructions = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    station = models.CharField(max_length=20, choices=MenuItem.STATION_CHOICES)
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


# Backward-compatible re-exports of Kitchen models split into apps/operations/models/kitchen.py
from .kitchen import KitchenStation, KOTTicket, KOTItem  # noqa: E402, F401
