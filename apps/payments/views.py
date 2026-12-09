"""
Payments serializers and viewsets.
"""
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from common.permissions import HasResourcePermission, IsShareholderReadOnly
from .models import Payment
from .serializers import (
    PaymentRefundSerializer,
    PaymentSerializer,
    CreatePaymentRequestSerializer,
    RefundPaymentRequestSerializer,
    SplitPaymentRequestSerializer,
)
from .services import PaymentService
from apps.billing.models import Folio


class PaymentViewSet(viewsets.ModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [HasResourcePermission('payments'), IsShareholderReadOnly]
    filterset_fields = ['property', 'folio', 'payment_method', 'status', 'gateway']
    search_fields = ['transaction_id', 'guest__first_name', 'guest__last_name']

    def get_queryset(self):
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False) or not user.is_authenticated:
            return Payment.objects.none()
        return Payment.objects.for_user(user).select_related(
            'property', 'folio', 'reservation', 'guest', 'recorded_by'
        ).prefetch_related('refunds')

    def update(self, request, *args, **kwargs):
        return Response(
            {
                'success': False,
                'error': {
                    'code': 'FINANCIAL_IMMUTABLE',
                    'message': 'Payments cannot be modified or deleted directly. Use refund workflows instead.',
                },
            },
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        serializer = CreatePaymentRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        folio = get_object_or_404(
            Folio.objects.for_user(request.user),
            id=data['folio_id'],
        )

        payment = PaymentService.record_payment(
            folio=folio,
            amount=data['amount'],
            payment_method=data.get('payment_method', 'CREDIT_CARD'),
            gateway=data.get('gateway', 'MANUAL_CASH'),
            transaction_id=data.get('transaction_id'),
            idempotency_key=data.get('idempotency_key'),
            recorded_by=request.user
        )

        return Response({
            'success': True,
            'payment': PaymentSerializer(payment).data,
            'folio_balance': float(folio.balance)
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'], url_path='split')
    def split_payment(self, request):
        serializer = SplitPaymentRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        folio = get_object_or_404(
            Folio.objects.for_user(request.user),
            id=data['folio_id'],
        )
        payments = PaymentService.record_split_payments(
            folio=folio,
            tenders=data['tenders'],
            recorded_by=request.user,
        )
        return Response({
            'success': True,
            'payments': PaymentSerializer(payments, many=True).data,
            'folio_balance': float(folio.balance),
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='refund')
    def refund(self, request, pk=None):
        payment = self.get_object()
        serializer = RefundPaymentRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        refund = PaymentService.process_refund(
            payment=payment,
            amount=data['amount'],
            reason=data['reason'],
            processed_by=request.user
        )

        return Response({
            'success': True,
            'refund': PaymentRefundSerializer(refund).data,
            'payment_status': payment.status,
            'folio_balance': float(payment.folio.balance)
        })
