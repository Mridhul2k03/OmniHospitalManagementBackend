"""
Corporate governance & shareholder portal API views.
All metrics and PDF exports are generated strictly from authorized database records.
"""
import uuid
from decimal import Decimal

from django.db.models import Sum
from django.http import HttpResponse
from rest_framework import status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions import HasResourcePermission, IsOrganizationAdmin, IsShareholderReadOnly
from common.tenancy.access import resolve_effective_organization
from apps.billing.models import Folio
from apps.rooms.models import Room
from .models import (
    DividendDistribution,
    ExecutiveAssignment,
    FinancialReport,
    PropertyGroup,
    Region,
)
from .selectors import (
    get_authorized_corporate_properties,
    get_financial_reports_for_user,
    get_shareholder_dividends_for_user,
    get_shareholder_profile_for_user,
)
from .serializers import (
    DividendDistributionSerializer,
    ExecutiveAssignmentSerializer,
    FinancialReportSerializer,
    PropertyGroupSerializer,
    RegionSerializer,
    ShareholderProfileSerializer,
)
from .services import CorporateAnalyticsService, CorporatePDFService


class _TenantBoundCorporateViewSet(viewsets.ModelViewSet):
    permission_classes = [IsOrganizationAdmin]

    def perform_create(self, serializer):
        org = resolve_effective_organization(self.request.user)
        if not org:
            raise PermissionDenied("Active organization context is required.")
        serializer.save(organization=org)


class RegionViewSet(_TenantBoundCorporateViewSet):
    serializer_class = RegionSerializer
    search_fields = ['name', 'code']

    def get_queryset(self):
        return Region.objects.for_user(self.request.user)


class PropertyGroupViewSet(_TenantBoundCorporateViewSet):
    serializer_class = PropertyGroupSerializer
    search_fields = ['name', 'code']

    def get_queryset(self):
        return PropertyGroup.objects.for_user(self.request.user).select_related('region')


class ExecutiveAssignmentViewSet(_TenantBoundCorporateViewSet):
    serializer_class = ExecutiveAssignmentSerializer
    filterset_fields = ['role', 'is_active']

    def get_queryset(self):
        return ExecutiveAssignment.objects.for_user(self.request.user).select_related('user').prefetch_related('assigned_regions')


# ──────────── Executive & Corporate Analytics ────────────

class CorporateKPIView(APIView):
    """
    GET /api/v1/corporate/kpis/ and /api/v1/executive/kpis/
    Consolidated corporate metrics computed from authorized DB records.
    """
    permission_classes = [HasResourcePermission('corporate'), IsShareholderReadOnly]

    def get(self, request):
        properties = get_authorized_corporate_properties(request.user)
        return Response({
            'success': True,
            'data': CorporateAnalyticsService.build_kpi_dashboard(properties),
        })


class PropertyComparisonView(APIView):
    permission_classes = [HasResourcePermission('corporate'), IsShareholderReadOnly]

    def get(self, request):
        properties = get_authorized_corporate_properties(request.user)
        return Response(CorporateAnalyticsService.build_property_comparison(properties))


class RevenueMixView(APIView):
    permission_classes = [HasResourcePermission('corporate'), IsShareholderReadOnly]

    def get(self, request):
        properties = get_authorized_corporate_properties(request.user)
        return Response(CorporateAnalyticsService.build_revenue_mix(properties))


class OccupancyTrendView(APIView):
    permission_classes = [HasResourcePermission('corporate'), IsShareholderReadOnly]

    def get(self, request):
        properties = get_authorized_corporate_properties(request.user)
        return Response(CorporateAnalyticsService.build_occupancy_trend(properties))


class ExportBoardPackView(APIView):
    """GET /api/v1/executive/export-board-pack/ — PDF Board Pack from authorized DB metrics."""
    permission_classes = [HasResourcePermission('corporate'), IsShareholderReadOnly]

    def get(self, request):
        properties = get_authorized_corporate_properties(request.user)
        dashboard = CorporateAnalyticsService.build_kpi_dashboard(properties)
        s = dashboard['summary']

        lines = [
            f"Authorized Properties: {s['total_properties']} | Total Rooms: {s['total_rooms']} | Occupied: {s['occupied_rooms']}",
            f"Blended Occupancy: {s['occupancy_pct']}% | ADR: ${s['adr']:,.2f} | RevPAR: ${s['revpar']:,.2f}",
            f"Gross Revenue: ${s['gross_revenue']:,.2f} | Net Revenue: ${s['net_revenue']:,.2f}",
        ]
        if not dashboard['properties']:
            lines.append("Empty State: No authorized properties or room inventory configured.")
        else:
            for p in dashboard['properties'][:12]:
                lines.append(
                    f"- {p['property_name']} ({p['property_code']}): Occ {p['occupancy_pct']}% | RevPAR ${p['revpar']:,.2f} | Gross ${p['gross_revenue']:,.2f}"
                )

        pdf_content = CorporatePDFService.render_lines("EXECUTIVE BOARD PACK - OMNI HMOS ENTERPRISE", lines)
        response = HttpResponse(pdf_content, content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="Executive_Board_Pack.pdf"'
        return response


# ──────────── Shareholder Portal ────────────

class ShareholderProfileView(APIView):
    """GET /api/v1/shareholder/profile/ — Strictly read-only profile for accredited shareholders."""
    permission_classes = [HasResourcePermission('shareholder'), IsShareholderReadOnly]

    def get(self, request):
        profile = get_shareholder_profile_for_user(request.user)
        if profile:
            dividends_ytd = DividendDistribution.objects.filter(
                shareholder=profile,
                status='DISBURSED',
            ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
            data = ShareholderProfileSerializer(profile).data
            data.update({
                "hasProfile": True,
                "registeredShares": int(profile.ownership_units),
                "votingPercentage": float(profile.ownership_percentage),
                "declaredDividendsYTD": f"${float(dividends_ytd):,.2f}",
            })
            return Response(data)

        return Response({
            "hasProfile": False,
            "registeredShares": 0,
            "votingPercentage": 0.0,
            "declaredDividendsYTD": "$0.00",
            "shareholderName": getattr(request.user, "full_name", ""),
        })


class ShareholderAssetsView(APIView):
    """GET /api/v1/shareholder/assets/ — Explicitly authorized corporate property portfolio only."""
    permission_classes = [HasResourcePermission('shareholder'), IsShareholderReadOnly]

    def get(self, request):
        properties = get_authorized_corporate_properties(request.user)
        assets = []
        for prop in properties:
            keys_count = Room.objects.filter(property=prop).count()
            revenue = Folio.objects.filter(property=prop).aggregate(
                total=Sum('total_charges')
            )['total'] or Decimal('0.00')
            location = f"{prop.city}, {prop.state}".strip(", ") if (prop.city or prop.state) else prop.country
            assets.append({
                "id": str(prop.id),
                "name": prop.name,
                "location": location,
                "keys": keys_count,
                "propertyType": prop.property_type,
                "currency": prop.currency,
                "grossRevenue": f"${float(revenue):,.2f}",
            })
        return Response(assets)


class ShareholderDividendVoucherView(APIView):
    """GET /api/v1/shareholder/dividends/{id}/voucher-pdf/ — Authorized shareholder voucher download."""
    permission_classes = [HasResourcePermission('shareholder'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        qs = get_shareholder_dividends_for_user(request.user)
        dividend = None
        is_valid_uuid = False
        try:
            uuid.UUID(str(pk))
            is_valid_uuid = True
            dividend = qs.filter(id=pk).first()
        except (ValueError, TypeError):
            is_valid_uuid = False

        role = getattr(request.user, 'role', '')
        is_admin = getattr(request.user, 'is_superuser', False) or role in ('SUPER_ADMIN', 'ORG_ADMIN')

        if dividend is None and (is_valid_uuid or not is_admin):
            return Response({"error": "Dividend distribution voucher not found."}, status=status.HTTP_404_NOT_FOUND)

        if dividend:
            lines = [
                f"Shareholder: {dividend.shareholder.user.full_name}",
                f"Period: {dividend.period_label} | Status: {dividend.status}",
                f"Amount: {dividend.amount} {dividend.currency} | Date: {dividend.disbursement_date or 'Pending'}",
            ]
        else:
            lines = [f"Reference Voucher ID: {pk}", "Status: No matching dividend record."]

        pdf_content = CorporatePDFService.render_lines("TAX WITHHOLDING VOUCHER", lines)
        response = HttpResponse(pdf_content, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="Dividend_Voucher_{pk}.pdf"'
        return response


class ShareholderFinancialDownloadView(APIView):
    """GET /api/v1/shareholder/financials/{id}/download/ — Certified filing PDF download."""
    permission_classes = [HasResourcePermission('shareholder'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        report = None
        try:
            uuid.UUID(str(pk))
            report = get_financial_reports_for_user(request.user).filter(id=pk).first()
        except (ValueError, TypeError):
            report = None

        if not report:
            return Response({"error": "Certified financial report not found."}, status=status.HTTP_404_NOT_FOUND)

        lines = [
            f"Title: {report.title}",
            f"Type: {report.report_type} | Period: {report.period_label}",
            f"Publish Date: {report.publish_date} | Certified: {'YES' if report.is_certified else 'NO'}",
        ]
        pdf_content = CorporatePDFService.render_lines("CERTIFIED FINANCIAL REPORT", lines)
        response = HttpResponse(pdf_content, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="Financial_Filing_{pk}.pdf"'
        return response


class ShareholderDividendViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DividendDistributionSerializer
    permission_classes = [HasResourcePermission('shareholder'), IsShareholderReadOnly]
    filterset_fields = ['status']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return DividendDistribution.objects.none()
        return get_shareholder_dividends_for_user(self.request.user)


class ShareholderReportViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = FinancialReportSerializer
    permission_classes = [HasResourcePermission('shareholder'), IsShareholderReadOnly]
    filterset_fields = ['report_type', 'is_certified']

    def get_queryset(self):
        return get_financial_reports_for_user(self.request.user)
