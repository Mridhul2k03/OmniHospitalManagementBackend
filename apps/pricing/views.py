"""Dynamic pricing API views delegating calculations & validation to DynamicPricingService."""
from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from common.permissions import HasResourcePermission, IsShareholderReadOnly
from common.tenancy.access import filter_queryset_by_property_scope, resolve_effective_organization
from apps.rooms.models import RoomType
from .models import DemandBand, DynamicPricingRule
from .selectors import get_pricing_rules_for_user
from .serializers import DynamicPricingRuleSerializer
from .services import DynamicPricingService


class DynamicPricingViewSet(viewsets.ModelViewSet):
    serializer_class = DynamicPricingRuleSerializer
    permission_classes = [HasResourcePermission('pricing'), IsShareholderReadOnly]
    pagination_class = None

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return DynamicPricingRule.objects.none()
        return get_pricing_rules_for_user(self.request.user)

    def perform_create(self, serializer):
        org = resolve_effective_organization(self.request.user)
        if not org:
            raise PermissionDenied("Active organization context is required.")
        serializer.save(organization=org)

    @action(detail=False, methods=["get"], url_path="rules")
    def rules(self, request):
        qs = self.get_queryset()
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"], url_path="demand-bands")
    def demand_bands(self, request):
        org = resolve_effective_organization(request.user)
        if not org:
            return Response(
                {"detail": "Active organization context is required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(DynamicPricingService.compute_demand_band_summary(request.user, self.get_queryset()))

    @action(detail=False, methods=["get"], url_path="effective-rates")
    def effective_rates(self, request):
        raw_date = request.query_params.get("date")
        target_date = date.today()
        if raw_date:
            try:
                target_date = date.fromisoformat(str(raw_date))
            except ValueError:
                raise ValidationError("Invalid date format (expected YYYY-MM-DD).")

        rt_qs = filter_queryset_by_property_scope(
            RoomType.objects.select_related("property", "property__organization"),
            request.user,
            property_field="property",
        )
        prop_id = request.query_params.get("propertyId")
        if prop_id:
            rt_qs = rt_qs.filter(property_id=prop_id)

        return Response([DynamicPricingService.resolve_effective_rate(rt, target_date=target_date) for rt in rt_qs])

    @action(detail=False, methods=["post"], url_path="overrides")
    def set_override(self, request):
        room_type_id = request.data.get("roomTypeId") or request.data.get("room_type_id")
        rule_id = request.data.get("ruleId") or request.data.get("rule_id")
        override_rate = request.data.get("overrideRate") if "overrideRate" in request.data else request.data.get("override_rate")
        reason = request.data.get("reason", "Revenue manager manual override")

        tenant = resolve_effective_organization(request.user)
        if not tenant:
            return Response(
                {"detail": "Active organization context is required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        rule = None
        if rule_id:
            rule = get_object_or_404(self.get_queryset(), id=rule_id)
        elif room_type_id:
            rule = self.get_queryset().filter(room_type_id=room_type_id).first()
            if not rule:
                rt = get_object_or_404(
                    filter_queryset_by_property_scope(
                        RoomType.objects.select_related("property"), request.user, property_field="property"
                    ),
                    id=room_type_id,
                )
                rule = DynamicPricingRule.objects.create(
                    organization=tenant,
                    room_type=rt,
                    demand_band=DemandBand.SURGE,
                    surge_multiplier=1.20,
                    priority=10,
                )

        if not rule:
            return Response({"detail": "Pricing rule or room category not found."}, status=status.HTTP_404_NOT_FOUND)

        updated = DynamicPricingService.apply_manual_override(tenant, request.user, rule, override_rate, reason=reason)
        return Response(DynamicPricingRuleSerializer(updated).data)

    @action(detail=True, methods=["delete"], url_path="overrides")
    def delete_override(self, request, pk=None):
        rule = self.get_object()
        DynamicPricingService.revoke_manual_override(rule.organization, request.user, rule)
        return Response({"success": True, "message": "Manual override revoked."}, status=status.HTTP_200_OK)
