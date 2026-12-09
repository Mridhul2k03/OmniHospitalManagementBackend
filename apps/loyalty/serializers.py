"""Loyalty serializers preserving existing camelCase API responses."""
from .models import GuestReview, LoyaltyMember, PromoCampaign


def serialize_loyalty_member(m: LoyaltyMember) -> dict:
    return {
        "id": str(m.id),
        "propertyId": str(m.property_id) if m.property_id else None,
        "guestId": str(m.guest_id) if m.guest_id else None,
        "guestName": m.guest_name,
        "tier": m.tier,
        "points": m.points,
        "staysCount": m.stays_count,
        "lifetimeSpend": float(m.lifetime_spend),
    }


def serialize_guest_review(r: GuestReview) -> dict:
    return {
        "id": str(r.id),
        "propertyId": str(r.property_id) if r.property_id else None,
        "name": r.reviewer_name,
        "rating": r.rating,
        "room": r.stay_reference,
        "comment": r.feedback,
        "date": str(r.review_date),
        "status": r.status,
        "managementResponse": r.management_response,
    }


def serialize_promo_campaign(c: PromoCampaign) -> dict:
    return {
        "id": str(c.id),
        "propertyId": str(c.property_id) if c.property_id else None,
        "name": c.campaign_name,
        "promoCode": c.promo_code,
        "discountPercentage": float(c.discount_percentage),
        "startDate": c.start_date.isoformat() if c.start_date else None,
        "endDate": c.end_date.isoformat() if c.end_date else None,
        "isActive": c.is_active,
    }
