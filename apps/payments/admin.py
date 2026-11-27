from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import Payment, PaymentRefund


@admin.register(Payment)
class PaymentAdmin(ModelAdmin):
    list_display = ('transaction_id', 'folio', 'amount', 'currency', 'payment_method', 'gateway', 'status', 'paid_at')
    list_filter = ('status', 'payment_method', 'gateway', 'property')
    search_fields = ('transaction_id', 'folio__folio_number')


@admin.register(PaymentRefund)
class PaymentRefundAdmin(ModelAdmin):
    list_display = ('refund_transaction_id', 'payment', 'amount', 'status', 'created_at')
    list_filter = ('status',)
    search_fields = ('refund_transaction_id', 'payment__transaction_id')
