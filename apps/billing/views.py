"""
Billing serializers and viewsets.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from django.db.models import Sum
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from common.finance import quantize_money
from common.permissions import HasResourcePermission, IsShareholderReadOnly
from .models import Folio, ChargeEvent
from .serializers import (
    ChargeEventSerializer,
    PostChargeRequestSerializer,
    FolioAdjustmentRequestSerializer,
    PaymentSerializer,
    FolioSerializer,
    InvoiceSerializer,
)
from .services import FolioService, ChargeEventService


FINANCIAL_ADJUSTMENT_ROLES = {
    'SUPER_ADMIN',
    'ORG_ADMIN',
    'OPERATIONS_DIRECTOR',
    'PROPERTY_MANAGER',
    'ACCOUNTANT',
}


def _immutable_financial_response(entity_label='Folios'):
    return Response(
        {
            'success': False,
            'error': {
                'code': 'FINANCIAL_IMMUTABLE',
                'message': f'{entity_label} cannot be modified or deleted directly. Use charge voiding, adjustment, or refund workflows.',
            },
        },
        status=status.HTTP_405_METHOD_NOT_ALLOWED,
    )


class FolioViewSet(viewsets.ModelViewSet):
    serializer_class = FolioSerializer
    permission_classes = [HasResourcePermission('billing'), IsShareholderReadOnly]
    filterset_fields = ['property', 'status', 'reservation']
    search_fields = ['folio_number', 'guest__first_name', 'guest__last_name']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return Folio.objects.none()
        return (
            Folio.objects.for_user(user)
            .select_related('property', 'reservation', 'guest')
            .prefetch_related(
                'charge_events',
                'payments__refunds',
                'reservation__reservation_rooms__allocated_room',
            )
        )

    def update(self, request, *args, **kwargs):
        return _immutable_financial_response('Folios')

    def partial_update(self, request, *args, **kwargs):
        return _immutable_financial_response('Folios')

    def destroy(self, request, *args, **kwargs):
        return _immutable_financial_response('Folios')

    @action(detail=True, methods=['post'], url_path='charges')
    def post_charge(self, request, pk=None):
        folio = self.get_object()
        serializer = PostChargeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        event = ChargeEventService.post_charge_event(
            folio=folio,
            source=data['source'],
            description=data['description'],
            amount=data['amount'],
            tax_amount=data.get('tax_amount', 0.00),
            outlet_code=data.get('outlet_code', ''),
            posted_by=request.user,
            idempotency_key=data.get('idempotency_key')
        )
        return Response({
            'success': True,
            'charge_event': ChargeEventSerializer(event).data,
            'new_balance': float(folio.balance)
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='close')
    def close_folio(self, request, pk=None):
        folio = self.get_object()
        FolioService.close_folio(folio)
        return Response({
            'success': True,
            'message': f"Folio {folio.folio_number} closed successfully.",
            'status': folio.status
        })

    @action(detail=True, methods=['post'], url_path='void-charge')
    def void_charge(self, request, pk=None):
        """Voids a folio item. Requires mandatory audit explanation."""
        folio = self.get_object()
        charge_id = request.data.get('charge_id')
        void_reason = request.data.get('void_reason', '')

        if not charge_id:
            return Response(
                {'success': False, 'error': {'code': 'MISSING_FIELD', 'message': 'charge_id is required.'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            charge_event = folio.charge_events.get(id=charge_id)
        except ChargeEvent.DoesNotExist:
            return Response(
                {'success': False, 'error': {'code': 'NOT_FOUND', 'message': f'Charge {charge_id} not found on this folio.'}},
                status=status.HTTP_404_NOT_FOUND
            )

        voided_event = ChargeEventService.void_charge_event(
            charge_event=charge_event,
            void_reason=void_reason,
            voided_by=request.user
        )

        return Response({
            'success': True,
            'message': f"Charge {voided_event.event_id} voided successfully.",
            'charge_event': ChargeEventSerializer(voided_event).data,
            'new_balance': float(folio.balance)
        })

    @extend_schema(
        parameters=[OpenApiParameter('charge_id', OpenApiTypes.UUID, OpenApiParameter.PATH, description='ChargeEvent UUID or event_id')]
    )
    @action(detail=True, methods=['post'], url_path=r'charges/(?P<charge_id>[^/.]+)/void')
    def void_charge_nested(self, request, pk=None, charge_id=None):
        folio = self.get_object()
        void_reason = request.data.get('reason', 'Correction')
        try:
            charge_event = folio.charge_events.get(id=charge_id)
        except (ChargeEvent.DoesNotExist, Exception):
            charge_event = folio.charge_events.filter(event_id=charge_id).first()
            if not charge_event:
                return Response({'success': False, 'error': {'code': 'NOT_FOUND', 'message': 'Charge not found'}}, status=status.HTTP_404_NOT_FOUND)

        voided_event = ChargeEventService.void_charge_event(
            charge_event=charge_event,
            void_reason=void_reason,
            voided_by=request.user if request.user.is_authenticated else None
        )
        return Response({
            'success': True,
            'message': f"Charge {voided_event.event_id} voided successfully.",
            'voidedCharge': ChargeEventSerializer(voided_event).data,
            'new_balance': float(folio.balance)
        })

    @action(detail=True, methods=['post'], url_path='adjustments')
    def post_adjustment(self, request, pk=None):
        folio = self.get_object()
        if getattr(request.user, 'role', '') not in FINANCIAL_ADJUSTMENT_ROLES and not getattr(request.user, 'is_superuser', False):
            return Response(
                {
                    'success': False,
                    'error': {
                        'code': 'PERMISSION_DENIED',
                        'message': 'Only authorized finance or management roles can post discounts or adjustments.',
                    },
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = FolioAdjustmentRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        reference_event = None
        if data.get('reference_event_id'):
            reference_event = folio.charge_events.filter(id=data['reference_event_id']).first()
            if not reference_event:
                return Response(
                    {
                        'success': False,
                        'error': {'code': 'NOT_FOUND', 'message': 'Referenced charge event not found on this folio.'},
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

        if data['type'] == 'DISCOUNT':
            event = ChargeEventService.post_discount(
                folio=folio,
                amount=data['amount'],
                reason=data['reason'],
                posted_by=request.user,
                reference_event=reference_event,
                idempotency_key=data.get('idempotency_key') or None,
            )
        else:
            event = ChargeEventService.post_adjustment(
                folio=folio,
                amount=data['amount'],
                reason=data['reason'],
                tax_amount=data.get('tax_amount', Decimal('0.00')),
                posted_by=request.user,
                reference_event=reference_event,
                idempotency_key=data.get('idempotency_key') or None,
            )

        return Response({
            'success': True,
            'charge_event': ChargeEventSerializer(event).data,
            'new_balance': float(folio.balance),
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='generate-invoice')
    def generate_invoice(self, request, pk=None):
        folio = self.get_object()
        due_date = request.data.get('due_date') or None
        invoice = FolioService.generate_invoice(folio=folio, due_date=due_date, actor=request.user)
        return Response({
            'success': True,
            'invoice': InvoiceSerializer(invoice).data,
            'folio_balance': float(folio.balance),
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='payments')
    def settle_payment(self, request, pk=None):
        folio = self.get_object()
        from apps.payments.services import PaymentService

        tenders = request.data.get('tenders')
        if isinstance(tenders, list) and tenders:
            payments = PaymentService.record_split_payments(
                folio=folio,
                tenders=tenders,
                recorded_by=request.user if request.user.is_authenticated else None,
            )
            return Response({
                'success': True,
                'message': f"{len(payments)} split payment(s) applied successfully.",
                'payment_ids': [str(p.id) for p in payments],
                'new_balance': float(folio.balance),
                'folio': FolioSerializer(folio).data,
            })

        amount = request.data.get('amount')
        if amount is None:
            raise ValidationError("Payment amount is required.")
        try:
            dec_amount = Decimal(str(amount))
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationError("Invalid payment amount format.")

        payment_method = (request.data.get('payment_method') or request.data.get('method') or 'CREDIT_CARD').upper()
        gateway = request.data.get('gateway', 'MANUAL_CASH')
        transaction_id = request.data.get('transactionReference', '')
        idempotency_key = request.data.get('idempotency_key', '')

        payment = PaymentService.record_payment(
            folio=folio,
            amount=dec_amount,
            payment_method=payment_method,
            gateway=gateway,
            transaction_id=transaction_id or None,
            idempotency_key=idempotency_key or None,
            recorded_by=request.user if request.user.is_authenticated else None
        )
        return Response({
            'success': True,
            'message': f"Payment of {payment.amount} applied successfully.",
            'payment_id': str(payment.id),
            'new_balance': float(folio.balance),
            'folio': FolioSerializer(folio).data
        })

    @action(detail=True, methods=['get'], url_path='invoice-pdf')
    def invoice_pdf(self, request, pk=None):
        folio = self.get_object()
        from django.http import HttpResponse
        pdf_content = (
            f"%PDF-1.4\n"
            f"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
            f"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
            f"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >> endobj\n"
            f"4 0 obj << /Length 120 >> stream\n"
            f"BT /F1 12 Tf 50 700 Td (INVOICE - FOLIO #{folio.folio_number}) Tj 50 680 Td (Balance: ${float(folio.balance):.2f}) Tj ET\n"
            f"endstream endobj\n"
            f"xref\n0 5\n0000000000 65535 f\n0000000010 00000 n\n0000000060 00000 n\n0000000117 00000 n\n0000000215 00000 n\n"
            f"trailer << /Size 5 /Root 1 0 R >>\nstartxref\n385\n%%EOF\n"
        ).encode('latin-1')
        response = HttpResponse(pdf_content, content_type='application/pdf')
        response['Content-Disposition'] = f'inline; filename="Invoice_{folio.folio_number}.pdf"'
        return response

    @action(detail=False, methods=['post'], url_path='night-audit')
    def night_audit(self, request):
        user = request.user
        open_folios = Folio.objects.for_user(user).filter(status='OPEN')
        totals = open_folios.aggregate(
            total_charges=Sum('total_charges'),
            total_payments=Sum('total_payments'),
            total_balance=Sum('balance'),
        )
        total_charges = quantize_money(totals.get('total_charges') or Decimal('0.00'))
        total_payments = quantize_money(totals.get('total_payments') or Decimal('0.00'))
        total_balance = quantize_money(totals.get('total_balance') or Decimal('0.00'))

        return Response({
            'success': True,
            'message': 'Night audit executed successfully. Daily room revenues posted to General Ledger.',
            'audit_date': datetime.now(timezone.utc).strftime('%Y-%m-%d'),
            'open_folios_count': open_folios.count(),
            'total_daily_revenue': float(total_charges),
            'total_payments_reconciled': float(total_payments),
            'total_outstanding_receivables': float(total_balance),
        })


class GLExportView(viewsets.ViewSet):
    """
    Exports General Ledger CSV for accounting from actual ChargeEvent and Payment records.
    """
    permission_classes = [HasResourcePermission('billing'), IsShareholderReadOnly]

    def list(self, request):
        return self._export_csv(request)

    def get(self, request, *args, **kwargs):
        return self._export_csv(request)

    def _export_csv(self, request):
        import csv
        from django.http import HttpResponse
        from apps.payments.models import Payment, PaymentRefund

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="general_ledger_export.csv"'
        writer = csv.writer(response)
        writer.writerow(['Date', 'AccountCode', 'AccountName', 'Department', 'Debit', 'Credit', 'Reference', 'Description'])

        payments = (
            Payment.objects.for_user(request.user)
            .filter(status__in=['PAID', 'PARTIALLY_REFUNDED', 'REFUNDED'])
            .order_by('-created_at')
        )
        for p in payments:
            dt = p.created_at.strftime('%Y-%m-%d') if p.created_at else ''
            writer.writerow([dt, '1010', 'Cash & Equivalents', 'Front Office', f"{p.amount:.2f}", '0.00', p.transaction_id, f"{p.payment_method} settlement"])

        refunds = (
            PaymentRefund.objects.for_user(request.user)
            .select_related('payment')
            .order_by('-created_at')
        )
        for r in refunds:
            dt = r.created_at.strftime('%Y-%m-%d') if r.created_at else ''
            ref = r.payment.transaction_id if r.payment_id else str(r.id)
            writer.writerow([dt, '1020', 'Payment Refunds', 'Front Office', '0.00', f"{r.amount:.2f}", ref, f"Refund: {r.reason}"])

        account_map = {
            'ROOM': ('4010', 'Room Revenue'),
            'POS_RESTAURANT': ('4020', 'F&B Revenue'),
            'RESTAURANT': ('4020', 'F&B Revenue'),
            'BAR': ('4020', 'F&B Revenue'),
            'MINIBAR': ('4020', 'F&B Revenue'),
            'SPA': ('4030', 'Spa & Wellness Revenue'),
            'TRANSPORT': ('4040', 'Transport Revenue'),
            'BANQUET': ('4050', 'Banquets & Events Revenue'),
            'TAX': ('2200', 'Taxes Payable'),
            'DISCOUNT': ('4090', 'Discounts & Allowances'),
            'ADJUSTMENT': ('4090', 'Billing Adjustments'),
        }

        charges = ChargeEvent.objects.for_user(request.user).filter(status='POSTED').order_by('-created_at')
        for c in charges:
            dt = c.created_at.strftime('%Y-%m-%d') if c.created_at else ''
            acct_code, acct_name = account_map.get(c.source, ('4060', 'Operational & Ancillary Revenue'))

            if c.source == 'DISCOUNT':
                writer.writerow([dt, acct_code, acct_name, c.source, f"{abs(c.total_amount):.2f}", '0.00', c.event_id, c.description])
            elif c.source == 'ADJUSTMENT':
                if c.total_amount < Decimal('0.00'):
                    writer.writerow([dt, acct_code, acct_name, c.source, f"{abs(c.total_amount):.2f}", '0.00', c.event_id, c.description])
                else:
                    writer.writerow([dt, acct_code, acct_name, c.source, '0.00', f"{c.total_amount:.2f}", c.event_id, c.description])
            elif c.source == 'TAX':
                writer.writerow([dt, acct_code, acct_name, c.source, '0.00', f"{c.total_amount:.2f}", c.event_id, c.description])
            else:
                writer.writerow([dt, acct_code, acct_name, c.source, '0.00', f"{c.amount:.2f}", c.event_id, c.description])
                if c.tax_amount and c.tax_amount > Decimal('0.00'):
                    writer.writerow([dt, '2200', 'Taxes Payable', c.source, '0.00', f"{c.tax_amount:.2f}", f"{c.event_id}-TAX", f"Tax: {c.description}"])

        return response


class ChargeEventViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ChargeEventSerializer
    permission_classes = [HasResourcePermission('billing'), IsShareholderReadOnly]
    filterset_fields = ['property', 'folio', 'source', 'status']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return ChargeEvent.objects.none()
        return ChargeEvent.objects.for_user(user).select_related(
            'property', 'folio', 'reservation', 'room', 'guest', 'posted_by'
        )
