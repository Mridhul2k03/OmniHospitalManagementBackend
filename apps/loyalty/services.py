"""Loyalty business operations, validations, and real DB analytics."""
from datetime import date
from decimal import Decimal, InvalidOperation
import uuid

from django.db import transaction
from django.db.models import Avg
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from common.tenancy.access import validate_tenant_and_property_access
from apps.guests.models import GuestProfile
from apps.properties.models import Property
from .models import GuestReview, LoyaltyMember, LoyaltyTier, PromoCampaign


class LoyaltyService:
    VALID_TIERS = {c[0] for c in LoyaltyTier.choices}

    @staticmethod
    def _resolve_optional_property(organization, user, property_id):
        if not property_id:
            return None
        try:
            pid = uuid.UUID(str(property_id))
        except (ValueError, TypeError):
            raise ValidationError("Invalid propertyId.")
        prop = Property.all_objects.filter(id=pid, organization=organization).first()
        if not prop:
            raise PermissionDenied("Property does not belong to the active organization.")
        validate_tenant_and_property_access(user, prop, label="Property")
        return prop

    @staticmethod
    def build_tier_summary(members_qs, reviews_qs) -> dict:
        silver_count = members_qs.filter(tier=LoyaltyTier.SILVER).count()
        gold_count = members_qs.filter(tier=LoyaltyTier.GOLD).count()
        plat_count = members_qs.filter(tier=LoyaltyTier.PLATINUM).count()
        total_members = silver_count + gold_count + plat_count

        rev_count = reviews_qs.count()
        avg_rating = 0.0
        nps_score = 0
        if rev_count > 0:
            avg_val = reviews_qs.aggregate(avg=Avg('rating'))['avg']
            if avg_val is not None:
                avg_rating = round(float(avg_val), 2)
            promoters = reviews_qs.filter(rating=5).count()
            detractors = reviews_qs.filter(rating__lte=3).count()
            nps_score = round((promoters - detractors) / rev_count * 100)

        return {
            "hasData": total_members > 0 or rev_count > 0,
            "totalMembers": total_members,
            "silverCount": silver_count,
            "goldCount": gold_count,
            "platinumCount": plat_count,
            "npsScore": nps_score,
            "averageRating": avg_rating,
            "totalReviews": rev_count,
        }

    @classmethod
    @transaction.atomic
    def enroll_member(cls, organization, user, data: dict) -> LoyaltyMember:
        prop = cls._resolve_optional_property(organization, user, data.get("propertyId") or data.get("property"))
        guest = None
        guest_id = data.get("guestId") or data.get("guest")
        if guest_id:
            guest = GuestProfile.objects.filter(id=guest_id, organization=organization).first()
            if not guest:
                raise PermissionDenied("Guest does not belong to the active organization.")

        guest_name = (data.get("guestName") or data.get("guest_name") or (guest.full_name if guest else "")).strip()
        if not guest_name:
            raise ValidationError("guestName is required.")

        tier = str(data.get("tier", LoyaltyTier.SILVER)).lower()
        if tier not in cls.VALID_TIERS:
            raise ValidationError(f"Invalid loyalty tier '{tier}'.")

        try:
            points = int(data.get("points", 0))
            stays_count = int(data.get("staysCount", data.get("stays_count", 0)))
            lifetime_spend = Decimal(str(data.get("lifetimeSpend", data.get("lifetime_spend", "0.00"))))
        except (ValueError, TypeError, InvalidOperation):
            raise ValidationError("Invalid numeric values for points, staysCount, or lifetimeSpend.")

        if points < 0 or stays_count < 0 or lifetime_spend < Decimal("0.00"):
            raise ValidationError("points, staysCount, and lifetimeSpend must be non-negative.")

        member = LoyaltyMember.objects.create(
            organization=organization,
            property=prop,
            guest=guest,
            guest_name=guest_name,
            guest_email=(data.get("guestEmail") or data.get("guest_email") or (guest.email if guest else "")),
            tier=tier,
            points=points,
            stays_count=stays_count,
            lifetime_spend=lifetime_spend,
        )
        emit_audit_event(
            action='LOYALTY_MEMBER_ENROLLED',
            resource_type='LoyaltyMember',
            resource_id=member.id,
            actor=user,
            organization=organization,
            metadata={'tier': tier, 'points': points},
        )
        return member

    @classmethod
    @transaction.atomic
    def create_review(cls, organization, user, data: dict) -> GuestReview:
        prop = cls._resolve_optional_property(organization, user, data.get("propertyId") or data.get("property"))
        reviewer_name = (data.get("reviewerName") or data.get("name") or "").strip()
        feedback = (data.get("feedback") or data.get("comment") or "").strip()
        stay_ref = (data.get("stayReference") or data.get("room") or "").strip()
        if not reviewer_name or not feedback:
            raise ValidationError("reviewerName and feedback are required.")

        try:
            rating = int(data.get("rating", 5))
        except (ValueError, TypeError):
            raise ValidationError("rating must be an integer between 1 and 5.")
        if rating < 1 or rating > 5:
            raise ValidationError("rating must be between 1 and 5.")

        return GuestReview.objects.create(
            organization=organization,
            property=prop,
            reviewer_name=reviewer_name,
            rating=rating,
            stay_reference=stay_ref or "General Stay",
            feedback=feedback,
            status="pending",
        )

    @classmethod
    @transaction.atomic
    def respond_to_review(cls, review: GuestReview, user, response_text: str) -> GuestReview:
        cleaned = (response_text or "").strip()
        if not cleaned:
            raise ValidationError("responseText is required to respond to a review.")

        locked = GuestReview.objects.select_for_update().get(pk=review.pk)
        locked.management_response = cleaned
        locked.status = "responded"
        locked.responded_by = user if getattr(user, 'is_authenticated', False) else None
        locked.responded_at = timezone.now()
        locked.save(update_fields=['management_response', 'status', 'responded_by', 'responded_at'])

        emit_audit_event(
            action='GUEST_REVIEW_RESPONDED',
            resource_type='GuestReview',
            resource_id=locked.id,
            actor=user,
            organization=locked.organization,
        )
        return locked

    @classmethod
    @transaction.atomic
    def create_campaign(cls, organization, user, data: dict) -> PromoCampaign:
        prop = cls._resolve_optional_property(organization, user, data.get("propertyId") or data.get("property"))
        name = (data.get("name") or data.get("campaign_name") or "").strip()
        code = (data.get("promoCode") or data.get("promo_code") or "").strip().upper()
        if not name or not code:
            raise ValidationError("Campaign name and promoCode are required.")

        raw_discount = data.get("discountPercentage") if "discountPercentage" in data else data.get("discount_percentage")
        if raw_discount is None:
            raw_discount = "10.00"
        try:
            discount = Decimal(str(raw_discount))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError("discountPercentage must be a valid decimal.")
        if discount <= Decimal("0.00") or discount > Decimal("100.00"):
            raise ValidationError("discountPercentage must be > 0 and <= 100.")

        start_date = None
        end_date = None
        if data.get("startDate"):
            try:
                start_date = date.fromisoformat(str(data["startDate"]))
            except ValueError:
                raise ValidationError("Invalid startDate format (YYYY-MM-DD).")
        if data.get("endDate"):
            try:
                end_date = date.fromisoformat(str(data["endDate"]))
            except ValueError:
                raise ValidationError("Invalid endDate format (YYYY-MM-DD).")
        if start_date and end_date and start_date > end_date:
            raise ValidationError("startDate cannot be after endDate.")

        if PromoCampaign.objects.filter(organization=organization, promo_code__iexact=code, is_active=True).exists():
            raise ValidationError(f"Active campaign with promoCode '{code}' already exists.")

        camp = PromoCampaign.objects.create(
            organization=organization,
            property=prop,
            campaign_name=name,
            promo_code=code,
            discount_percentage=discount,
            start_date=start_date,
            end_date=end_date,
            is_active=bool(data.get("isActive", True)),
        )
        emit_audit_event(
            action='PROMO_CAMPAIGN_CREATED',
            resource_type='PromoCampaign',
            resource_id=camp.id,
            actor=user,
            organization=organization,
            metadata={'promo_code': camp.promo_code, 'discount': str(camp.discount_percentage)},
        )
        return camp
