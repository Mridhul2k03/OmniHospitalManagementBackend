import uuid
from django.db import models
from apps.organizations.models import Organization
from apps.properties.models import Property
from apps.guests.models import GuestProfile


class LoyaltyTier(models.TextChoices):
    SILVER = "silver", "Silver Tier"
    GOLD = "gold", "Gold Tier"
    PLATINUM = "platinum", "Platinum Tier"


class LoyaltyMember(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="loyalty_members")
    property = models.ForeignKey(
        Property, on_delete=models.SET_NULL, null=True, blank=True, related_name="loyalty_members"
    )
    guest = models.ForeignKey(
        GuestProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name="loyalty_memberships"
    )
    guest_name = models.CharField(max_length=150)
    guest_email = models.EmailField(blank=True)
    tier = models.CharField(max_length=20, choices=LoyaltyTier.choices, default=LoyaltyTier.SILVER)
    points = models.IntegerField(default=0)
    stays_count = models.IntegerField(default=0)
    lifetime_spend = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-points']
        constraints = [
            models.CheckConstraint(condition=models.Q(points__gte=0), name='loyalty_nonneg_points'),
            models.CheckConstraint(condition=models.Q(stays_count__gte=0), name='loyalty_nonneg_stays'),
            models.CheckConstraint(condition=models.Q(lifetime_spend__gte=0), name='loyalty_nonneg_spend'),
        ]

    def __str__(self):
        return f"{self.guest_name} ({self.tier.upper()} - {self.points} pts)"


class GuestReview(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="guest_reviews")
    property = models.ForeignKey(
        Property, on_delete=models.SET_NULL, null=True, blank=True, related_name="guest_reviews"
    )
    guest = models.ForeignKey(
        GuestProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviews"
    )
    reviewer_name = models.CharField(max_length=150)
    rating = models.IntegerField(default=5)
    stay_reference = models.CharField(max_length=100)
    feedback = models.TextField()
    review_date = models.DateField(auto_now_add=True)
    status = models.CharField(max_length=20, default="pending")  # pending, responded
    management_response = models.TextField(blank=True, default="")
    responded_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='responded_reviews'
    )
    responded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-review_date']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1) & models.Q(rating__lte=5),
                name='loyalty_review_rating_1_to_5',
            ),
        ]

    def __str__(self):
        return f"{self.reviewer_name} ({self.rating} stars) - {self.stay_reference}"


class PromoCampaign(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="promo_campaigns")
    property = models.ForeignKey(
        Property, on_delete=models.SET_NULL, null=True, blank=True, related_name="promo_campaigns"
    )
    campaign_name = models.CharField(max_length=150)
    promo_code = models.CharField(max_length=50)
    discount_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=10.00)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(discount_percentage__gt=0) & models.Q(discount_percentage__lte=100),
                name='loyalty_campaign_pct_0_100',
            ),
        ]

    def __str__(self):
        return f"{self.campaign_name} ({self.promo_code} - {self.discount_percentage}%)"
