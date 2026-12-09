"""Inventory and procurement models."""
from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property
from apps.accounts.models import User


class StockCategory(TenantScopedModel):
    """Inventory categories (Bar Spirits, Guest Amenities, Linens, F&B Provisions, etc.)"""
    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='stock_categories')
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
        constraints = [
            models.CheckConstraint(
                condition=models.Q(current_stock__gte=Decimal('0.00')),
                name='stock_item_nonneg_stock',
            ),
            models.CheckConstraint(
                condition=models.Q(reorder_point__gte=Decimal('0.00')),
                name='stock_item_nonneg_reorder',
            ),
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

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, blank=True, related_name='stock_movements')
    stock_item = models.ForeignKey(StockItem, on_delete=models.CASCADE, related_name='movements')
    movement_type = models.CharField(max_length=16, choices=MOVEMENT_TYPES, db_index=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=300, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    idempotency_key = models.CharField(max_length=128, blank=True, default='')
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')

    class Meta(TenantScopedModel.Meta):
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['stock_item', 'movement_type']),
            models.Index(fields=['property', 'created_at']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['organization', 'idempotency_key'],
                condition=models.Q(idempotency_key__gt=''),
                name='unique_stock_movement_idempotency',
            ),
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
    supplier_contact = models.CharField(max_length=200, blank=True, default='')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='dispatched', db_index=True)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    ordered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='purchase_orders')
    received_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='received_purchase_orders')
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
