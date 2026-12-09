"""Billing and Folio serializers."""
from rest_framework import serializers
from .models import Folio, ChargeEvent, Invoice


class ChargeEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChargeEvent
        fields = '__all__'
        read_only_fields = ('id', 'event_id', 'total_amount', 'created_at', 'updated_at')


class PostChargeRequestSerializer(serializers.Serializer):
    source = serializers.CharField(default='OTHER')
    description = serializers.CharField()
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    tax_amount = serializers.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    outlet_code = serializers.CharField(required=False, allow_blank=True)
    room_id = serializers.UUIDField(required=False, allow_null=True)
    idempotency_key = serializers.CharField(required=False, allow_blank=True)


class FolioAdjustmentRequestSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=['DISCOUNT', 'ADJUSTMENT'], default='ADJUSTMENT')
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    tax_amount = serializers.DecimalField(max_digits=10, decimal_places=2, default=0.00, required=False)
    reason = serializers.CharField()
    reference_event_id = serializers.UUIDField(required=False, allow_null=True)
    idempotency_key = serializers.CharField(required=False, allow_blank=True)


class FolioPaymentSummarySerializer(serializers.ModelSerializer):
    class Meta:
        from apps.payments.models import Payment
        model = Payment
        fields = '__all__'


# Backward compatibility alias
PaymentSerializer = FolioPaymentSummarySerializer


class FolioSerializer(serializers.ModelSerializer):
    charge_events = ChargeEventSerializer(many=True, read_only=True)
    payments = FolioPaymentSummarySerializer(many=True, read_only=True)
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    property_name = serializers.CharField(source='property.name', read_only=True)
    reservation_code = serializers.CharField(source='reservation.confirmation_code', read_only=True)
    room_number = serializers.SerializerMethodField()

    class Meta:
        model = Folio
        fields = '__all__'
        read_only_fields = ('id', 'folio_number', 'total_charges', 'total_payments', 'balance', 'created_at', 'updated_at')

    def get_room_number(self, obj) -> str:
        try:
            if obj.reservation:
                res_room = obj.reservation.reservation_rooms.first()
                if res_room and res_room.allocated_room:
                    return res_room.allocated_room.room_number
        except Exception:
            pass
        return ''


class InvoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invoice
        fields = '__all__'
        read_only_fields = ('id', 'created_at', 'updated_at')
