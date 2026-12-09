"""Corporate KPI, revenue mix, occupancy analytics, and PDF document services."""
import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List

from django.db.models import Avg, Q, Sum

from apps.billing.models import ChargeEvent, Folio
from apps.loyalty.models import GuestReview
from apps.payments.models import PaymentRefund
from apps.reservations.models import Reservation
from apps.rooms.models import Room


def _round2(val: Decimal) -> float:
    return float(val.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


class CorporatePDFService:
    """Builds valid minimal PDF-1.4 documents from real DB records with proper xref offsets."""

    @staticmethod
    def _escape_pdf_text(text: str) -> str:
        return str(text).replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')

    @classmethod
    def render_lines(cls, title: str, lines: List[str]) -> bytes:
        ops = [f"BT /F1 14 Tf 50 740 Td ({cls._escape_pdf_text(title)}) Tj"]
        y = 710
        for line in lines:
            if y < 60:
                break
            ops.append(f"1 0 0 1 50 {y} Tm /F1 10 Tf ({cls._escape_pdf_text(line)}) Tj")
            y -= 18
        ops.append("ET")
        stream_body = "\n".join(ops) + "\n"

        parts = [b"%PDF-1.4\n"]
        offsets = [0]

        def _add_obj(body_bytes: bytes):
            offsets.append(sum(len(p) for p in parts))
            parts.append(body_bytes)

        _add_obj(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
        _add_obj(b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n")
        _add_obj(
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >> endobj\n"
        )
        stream_bytes = stream_body.encode('latin-1', errors='replace')
        _add_obj(
            f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode('latin-1')
            + stream_bytes
            + b"endstream endobj\n"
        )
        _add_obj(b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n")

        xref_offset = sum(len(p) for p in parts)
        xref_lines = [f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode('latin-1')]
        for off in offsets[1:]:
            xref_lines.append(f"{off:010d} 00000 n \n".encode('latin-1'))
        trailer = (
            f"trailer << /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode('latin-1')

        return b"".join(parts + xref_lines + [trailer])


class CorporateAnalyticsService:
    """
    Unified analytics computations backed strictly by authorized DB records.
    Canonical formulas:
    - Occupancy (%) = (occupied_rooms / total_rooms) * 100
    - RevPAR        = gross_revenue / total_rooms
    - ADR           = gross_revenue / sold_units (rooms_sold from IN_HOUSE/CHECKED_OUT stays, or occupied_rooms)
    """

    @staticmethod
    def compute_property_metrics(prop) -> Dict[str, Any]:
        total_rooms = Room.objects.filter(property=prop).count()
        occupied_rooms = Room.objects.filter(property=prop, status='OCCUPIED').count()
        gross_revenue = Folio.objects.filter(property=prop).aggregate(
            total=Sum('total_charges')
        )['total'] or Decimal('0.00')
        refunds = PaymentRefund.objects.filter(
            payment__property=prop, status='PROCESSED'
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        net_revenue = max(Decimal('0.00'), gross_revenue - refunds)

        rooms_sold = Reservation.objects.filter(
            property=prop, status__in=('IN_HOUSE', 'CHECKED_OUT')
        ).count()
        effective_sold = rooms_sold if rooms_sold > 0 else occupied_rooms

        occupancy_pct = round((occupied_rooms / total_rooms) * 100, 1) if total_rooms > 0 else 0.0
        revpar = _round2(gross_revenue / total_rooms) if total_rooms > 0 else 0.0
        adr = _round2(gross_revenue / effective_sold) if effective_sold > 0 else 0.0

        return {
            'property': prop,
            'total_rooms': total_rooms,
            'occupied_rooms': occupied_rooms,
            'effective_sold': effective_sold,
            'gross_revenue_dec': gross_revenue,
            'net_revenue_dec': net_revenue,
            'occupancy_pct': occupancy_pct,
            'revpar': revpar,
            'adr': adr,
        }

    @classmethod
    def build_kpi_dashboard(cls, properties_qs) -> Dict[str, Any]:
        props = list(properties_qs)
        if not props:
            return {
                'hasData': False,
                'emptyStateReason': 'No authorized properties found for the active organization scope.',
                'summary': {
                    'total_properties': 0,
                    'total_rooms': 0,
                    'occupied_rooms': 0,
                    'occupancy_pct': 0.0,
                    'gross_revenue': 0.0,
                    'net_revenue': 0.0,
                    'adr': 0.0,
                    'revpar': 0.0,
                },
                'properties': [],
            }

        breakdown = []
        total_rooms = 0
        total_occupied = 0
        total_sold = 0
        total_gross = Decimal('0.00')
        total_net = Decimal('0.00')

        for prop in props[:20]:
            m = cls.compute_property_metrics(prop)
            total_rooms += m['total_rooms']
            total_occupied += m['occupied_rooms']
            total_sold += m['effective_sold']
            total_gross += m['gross_revenue_dec']
            total_net += m['net_revenue_dec']
            breakdown.append({
                'property_id': str(prop.id),
                'property_name': prop.name,
                'property_code': prop.code,
                'total_rooms': m['total_rooms'],
                'occupied_rooms': m['occupied_rooms'],
                'occupancy_pct': m['occupancy_pct'],
                'gross_revenue': _round2(m['gross_revenue_dec']),
                'net_revenue': _round2(m['net_revenue_dec']),
                'adr': m['adr'],
                'revpar': m['revpar'],
            })

        occupancy_pct = round((total_occupied / total_rooms) * 100, 1) if total_rooms > 0 else 0.0
        revpar = _round2(total_gross / total_rooms) if total_rooms > 0 else 0.0
        adr = _round2(total_gross / total_sold) if total_sold > 0 else 0.0

        return {
            'hasData': total_rooms > 0 or total_gross > 0,
            'summary': {
                'total_properties': len(props),
                'total_rooms': total_rooms,
                'occupied_rooms': total_occupied,
                'occupancy_pct': occupancy_pct,
                'gross_revenue': _round2(total_gross),
                'net_revenue': _round2(total_net),
                'adr': adr,
                'revpar': revpar,
            },
            'properties': breakdown,
        }

    @classmethod
    def build_property_comparison(cls, properties_qs) -> List[Dict[str, Any]]:
        result = []
        for prop in properties_qs:
            m = cls.compute_property_metrics(prop)
            prop_rating = GuestReview.objects.filter(
                organization=prop.organization
            ).filter(
                Q(property=prop) | Q(property__isnull=True)
            ).aggregate(avg=Avg('rating'))['avg']

            result.append({
                'propertyId': str(prop.id),
                'propertyName': prop.name,
                'city': prop.city,
                'totalRooms': m['total_rooms'],
                'occupiedRooms': m['occupied_rooms'],
                'occupancyRate': m['occupancy_pct'],
                'revPar': m['revpar'],
                'adr': m['adr'],
                'revenue': _round2(m['gross_revenue_dec']),
                'netRevenue': _round2(m['net_revenue_dec']),
                'gopPar': None,
                'expenseLedgerAvailable': False,
                'rating': round(float(prop_rating), 2) if prop_rating is not None else 0.0,
            })
        return result

    @classmethod
    def build_revenue_mix(cls, properties_qs) -> List[Dict[str, Any]]:
        props = list(properties_qs)
        if not props:
            return []

        events = ChargeEvent.objects.filter(property__in=props, status='POSTED')
        category_specs = [
            ('Room Charges', ['ROOM_RATE']),
            ('Food & Beverage', ['POS_RESTAURANT', 'ROOM_SERVICE', 'MINIBAR']),
            ('Spa & Wellness', ['SPA']),
            ('Transport & Fleet', ['TRANSPORT']),
            ('Banquets & Events', ['BANQUET']),
            ('Other Services', ['ACTIVITIES', 'LAUNDRY', 'DAMAGE', 'OTHER']),
        ]
        amounts = []
        grand_total = Decimal('0.00')
        for label, sources in category_specs:
            amt = events.filter(source__in=sources).aggregate(s=Sum('total_amount'))['s'] or Decimal('0.00')
            amounts.append((label, amt))
            grand_total += amt

        res = []
        for label, amt in amounts:
            pct = round(float(amt / grand_total * 100), 1) if grand_total > 0 else 0.0
            res.append({
                'category': label,
                'amount': _round2(amt),
                'percentage': pct,
            })
        return res

    @classmethod
    def build_occupancy_trend(cls, properties_qs) -> List[Dict[str, Any]]:
        properties = list(properties_qs[:10])
        if not properties:
            return []

        today = date.today()
        months = []
        for offset in range(5, -1, -1):
            m = today.month - offset
            y = today.year
            while m <= 0:
                m += 12
                y -= 1
            last_day = calendar.monthrange(y, m)[1]
            start_d = date(y, m, 1)
            end_d = date(y, m, last_day)
            entry = {"month": start_d.strftime("%b")}
            for prop in properties:
                total_rooms = Room.objects.filter(property=prop).count()
                if total_rooms == 0:
                    entry[prop.code] = 0.0
                    continue
                res_qs = Reservation.objects.filter(
                    property=prop,
                    status__in=('CONFIRMED', 'IN_HOUSE', 'CHECKED_IN', 'CHECKED_OUT'),
                    check_in_date__lte=end_d,
                    check_out_date__gte=start_d,
                )
                room_nights = 0
                for r in res_qs:
                    overlap_start = max(r.check_in_date, start_d)
                    overlap_end = min(r.check_out_date, end_d)
                    if overlap_end >= overlap_start:
                        room_nights += (overlap_end - overlap_start).days or 1
                capacity = total_rooms * last_day
                entry[prop.code] = round(min(100.0, room_nights / capacity * 100), 1) if capacity > 0 else 0.0
            months.append(entry)
        return months
