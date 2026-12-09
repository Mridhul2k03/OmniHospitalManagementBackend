"""Payment and refund serializers."""
from rest_framework import serializers
from .models import Payment, PaymentRefund


class PaymentRefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentRefund
        fields = '__all__'
        read_only_fields = ('id', 'refund_transaction_id', 'created_at', 'updated_at')


class PaymentSerializer(serializers.ModelSerializer):
    refunds = PaymentRefundSerializer(many=True, read_only=True)
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    folio_number = serializers.CharField(source='folio.folio_number', read_only=True)

    class Meta:
        model = Payment
        fields = '__all__'
        read_only_fields = ('id', 'transaction_id', 'status', 'paid_at', 'created_at', 'updated_at')


class CreatePaymentRequestSerializer(serializers.Serializer):
    folio_id = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    payment_method = serializers.CharField(default='CREDIT_CARD')
    gateway = serializers.CharField(default='MANUAL_CASH')
    transaction_id = serializers.CharField(required=False, allow_blank=True)
    idempotency_key = serializers.CharField(required=False, allow_blank=True)


class RefundPaymentRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    reason = serializers.CharField()


class SplitPaymentTenderSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    payment_method = serializers.CharField(default='CREDIT_CARD')
    gateway = serializers.CharField(default='MANUAL_CASH')
    transaction_id = serializers.CharField(required=False, allow_blank=True)
    idempotency_key = serializers.CharField(required=False, allow_blank=True)


class SplitPaymentRequestSerializer(serializers.Serializer):
    folio_id = serializers.UUIDField()
    tenders = SplitPaymentTenderSerializer(many=True, allow_empty=False)
