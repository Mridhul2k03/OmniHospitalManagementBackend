"""Loyalty API views preserving existing routes while delegating business rules to LoyaltyService."""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from common.permissions import HasResourcePermission, IsShareholderReadOnly
from common.tenancy.access import resolve_effective_organization
from .selectors import (
    get_guest_reviews_for_user,
    get_loyalty_members_for_user,
    get_promo_campaigns_for_user,
)
from .serializers import (
    serialize_guest_review,
    serialize_loyalty_member,
    serialize_promo_campaign,
)
from .services import LoyaltyService


class LoyaltyViewSet(viewsets.ViewSet):
    permission_classes = [HasResourcePermission('loyalty'), IsShareholderReadOnly]

    def _require_tenant(self, request):
        return resolve_effective_organization(request.user)

    @action(detail=False, methods=["get"], url_path="tiers")
    def get_tier_summary(self, request):
        prop_id = request.query_params.get("propertyId")
        members_qs = get_loyalty_members_for_user(request.user, property_id=prop_id)
        reviews_qs = get_guest_reviews_for_user(request.user, property_id=prop_id)
        return Response(LoyaltyService.build_tier_summary(members_qs, reviews_qs))

    @action(detail=False, methods=["get", "post"], url_path="members")
    def members(self, request):
        if request.method == "GET":
            qs = get_loyalty_members_for_user(request.user, property_id=request.query_params.get("propertyId"))
            return Response([serialize_loyalty_member(m) for m in qs])

        tenant = self._require_tenant(request)
        if not tenant:
            return Response({"error": "Active organization context required."}, status=status.HTTP_403_FORBIDDEN)
        member = LoyaltyService.enroll_member(tenant, request.user, request.data)
        return Response(serialize_loyalty_member(member), status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get", "post"], url_path="reviews")
    def reviews(self, request):
        if request.method == "GET":
            qs = get_guest_reviews_for_user(request.user, property_id=request.query_params.get("propertyId"))
            return Response([serialize_guest_review(r) for r in qs])

        tenant = self._require_tenant(request)
        if not tenant:
            return Response({"error": "Active organization context required."}, status=status.HTTP_403_FORBIDDEN)
        review = LoyaltyService.create_review(tenant, request.user, request.data)
        return Response(serialize_guest_review(review), status=status.HTTP_201_CREATED)

    @extend_schema(
        parameters=[OpenApiParameter('id', OpenApiTypes.UUID, OpenApiParameter.PATH, description='GuestReview UUID')]
    )
    @action(detail=True, methods=["post"], url_path="respond")
    def respond_to_review(self, request, pk=None):
        review = get_guest_reviews_for_user(request.user).filter(id=pk).first()
        if not review:
            return Response({"error": "Review not found."}, status=status.HTTP_404_NOT_FOUND)

        response_text = request.data.get("responseText") if "responseText" in request.data else request.data.get("managementResponse", "")
        updated = LoyaltyService.respond_to_review(review, request.user, response_text)
        return Response({
            "success": True,
            "status": updated.status,
            "message": "Management response sent to guest.",
            "review": {
                "id": str(updated.id),
                "name": updated.reviewer_name,
                "status": updated.status,
                "managementResponse": updated.management_response,
            },
        })

    @action(detail=False, methods=["get", "post"], url_path="campaigns")
    def campaigns(self, request):
        if request.method == "GET":
            qs = get_promo_campaigns_for_user(request.user, property_id=request.query_params.get("propertyId"))
            return Response([serialize_promo_campaign(c) for c in qs])

        tenant = self._require_tenant(request)
        if not tenant:
            return Response({"error": "Active organization context required."}, status=status.HTTP_403_FORBIDDEN)
        camp = LoyaltyService.create_campaign(tenant, request.user, request.data)
        serialized = serialize_promo_campaign(camp)
        return Response({
            "success": True,
            "promoCode": camp.promo_code,
            "campaign": serialized,
        }, status=status.HTTP_201_CREATED)
