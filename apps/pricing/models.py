import uuid
from decimal import Decimal
from django.db import models
from apps.organizations.models import Organization
from apps.rooms.models import RoomType


class DemandBand(models.TextChoices):
    LOW = "low", "Low Demand"
    NORMAL = "normal", "Normal Demand"
    HIGH = "high", "High Demand"
    SURGE = "surge", "Surge Demand"


class DynamicPricingRule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="pricing_rules")
    room_type = models.ForeignKey(RoomType, on_delete=models.CASCADE, related_name="pricing_rules")
    demand_band = models.CharField(max_length=20, choices=DemandBand.choices, default=DemandBand.NORMAL)
    surge_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=1.00)
    priority = models.PositiveIntegerField(default=100, help_text="Lower value = higher precedence")
    is_active = models.BooleanField(default=True, db_index=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    min_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    max_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    is_manual_override = models.BooleanField(default=False)
    manual_override_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    override_reason = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_manual_override', 'priority', '-updated_at', '-created_at']
        indexes = [
            models.Index(fields=['organization', 'room_type', 'is_active', 'priority']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(surge_multiplier__gt=0),
                name='pricing_positive_surge_multiplier',
            ),
            models.CheckConstraint(
                condition=models.Q(manual_override_rate__isnull=True) | models.Q(manual_override_rate__gte=0),
                name='pricing_nonneg_override_rate',
            ),
        ]

    def __str__(self):
        return f"{self.room_type.name} ({self.demand_band}) - {self.calculated_rate}"

    @property
    def calculated_rate(self):
        if self.is_manual_override and self.manual_override_rate is not None:
            return round(float(self.manual_override_rate), 2)
        base = Decimal(str(getattr(self.room_type, 'base_price', getattr(self.room_type, 'base_rate', 0)) or 0))
        rate = base * Decimal(str(self.surge_multiplier))
        if self.min_rate is not None:
            rate = max(rate, Decimal(str(self.min_rate)))
        if self.max_rate is not None:
            rate = min(rate, Decimal(str(self.max_rate)))
        return round(float(rate), 2)
