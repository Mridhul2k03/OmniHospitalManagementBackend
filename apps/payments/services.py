"""
Payment processing, split-payment settlement, and refund reconciliation services (Segment 09).
Enforces Decimal currency quantization, folio/payment row locking, and audit trails.
"""
import uuid
from decimal import Decimal
from django.db import transaction, models
from rest_framework.exceptions import ValidationError
from common.auditing import emit_audit_event
from common.finance import assert_positive_money, quantize_money
from apps.billing.models import Folio
from .models import Payment, PaymentRefund


class PaymentService:
    @classmethod
    def record_payment(
        cls,
        folio,
        amount,
        payment_method='CREDIT_CARD',
        gateway='MANUAL_CASH',
        transaction_id=None,
        idempotency_key=None,
        recorded_by=None,
        gateway_payload=None
    ):
        currency = getattr(folio, 'currency', 'USD')
        dec_amount = assert_positive_money(amount, currency=currency, field_name='amount')
        caller_folio = folio

        with transaction.atomic():
            locked_folio = Folio.objects.select_for_update().get(pk=folio.pk)

            # Concurrency-safe idempotency check inside folio lock
            if idempotency_key:
                existing = Payment.objects.filter(
                    property=locked_folio.property,
                    idempotency_key=idempotency_key
                ).first()
                if existing:
                    return existing

            if locked_folio.status in ('CLOSED', 'SUSPENDED'):
                raise ValidationError(
                    f"Cannot record payment on a {locked_folio.status} folio."
                )

            if not transaction_id:
                transaction_id = f"TXN-{uuid.uuid4().hex[:10].upper()}"

            payment = Payment.objects.create(
                organization=locked_folio.organization,
                property=locked_folio.property,
                folio=locked_folio,
                reservation=locked_folio.reservation,
                guest=locked_folio.guest,
                amount=dec_amount,
                currency=locked_folio.currency,
                payment_method=payment_method,
                gateway=gateway,
                status='PAID',
                transaction_id=transaction_id,
                idempotency_key=idempotency_key or '',
                gateway_payload=gateway_payload or {},
                recorded_by=recorded_by
            )

            locked_folio.recalculate_balance()

            if locked_folio.reservation:
                current_paid = quantize_money(locked_folio.reservation.paid_amount or '0.00', locked_folio.currency)
                locked_folio.reservation.paid_amount = current_paid + dec_amount
                locked_folio.reservation.save(update_fields=['paid_amount', 'updated_at'])

            emit_audit_event(
                action='PAYMENT_RECORDED',
                resource_type='Payment',
                resource_id=payment.id,
                actor=recorded_by,
                organization=locked_folio.organization,
                metadata={'amount': str(dec_amount), 'currency': locked_folio.currency, 'gateway': gateway},
            )

        caller_folio.total_charges = locked_folio.total_charges
        caller_folio.total_payments = locked_folio.total_payments
        caller_folio.balance = locked_folio.balance
        caller_folio.status = locked_folio.status
        return payment

    @classmethod
    def record_split_payments(cls, folio, tenders, recorded_by=None):
        """
        Atomically record multiple split payment tenders against a single folio
        within one locked transaction boundary.
        """
        if not tenders or len(tenders) < 1:
            raise ValidationError("Provide at least one payment tender.")

        caller_folio = folio
        recorded = []
        with transaction.atomic():
            locked_folio = Folio.objects.select_for_update().get(pk=folio.pk)
            if locked_folio.status in ('CLOSED', 'SUSPENDED'):
                raise ValidationError(f"Cannot record split payments on a {locked_folio.status} folio.")

            for idx, item in enumerate(tenders):
                p = cls.record_payment(
                    folio=locked_folio,
                    amount=item['amount'],
                    payment_method=item.get('payment_method', 'CREDIT_CARD'),
                    gateway=item.get('gateway', 'MANUAL_CASH'),
                    transaction_id=item.get('transaction_id'),
                    idempotency_key=item.get('idempotency_key') or f"split-{locked_folio.id}-{idx}-{uuid.uuid4().hex[:6]}",
                    recorded_by=recorded_by,
                )
                recorded.append(p)

            locked_folio.recalculate_balance()

        caller_folio.total_charges = locked_folio.total_charges
        caller_folio.total_payments = locked_folio.total_payments
        caller_folio.balance = locked_folio.balance
        caller_folio.status = locked_folio.status
        return recorded

    @classmethod
    def process_refund(cls, payment, amount, reason, processed_by=None):
        dec_amount = assert_positive_money(amount, currency=getattr(payment, 'currency', 'USD'), field_name='amount')
        if not reason or not str(reason).strip():
            raise ValidationError("A refund reason is required for audit compliance.")

        caller_payment = payment
        caller_folio = payment.folio
        refund_tx_id = f"REF-{uuid.uuid4().hex[:10].upper()}"

        with transaction.atomic():
            # Lock payment and folio rows strictly to serialize concurrent refunds
            payment_locked = Payment.objects.select_for_update().get(pk=payment.pk)
            folio_locked = Folio.objects.select_for_update().get(pk=payment_locked.folio_id)

            if payment_locked.status in ('FAILED', 'PENDING', 'AUTHORIZED'):
                raise ValidationError(f"Cannot refund a payment with status '{payment_locked.status}'.")

            cumulative_refunded_locked = payment_locked.refunds.filter(status='PROCESSED').aggregate(
                total=models.Sum('amount')
            )['total'] or Decimal('0.00')
            remaining_refundable_locked = quantize_money(
                payment_locked.amount - cumulative_refunded_locked,
                payment_locked.currency,
            )

            if dec_amount > remaining_refundable_locked:
                raise ValidationError(
                    f"Refund amount ({dec_amount}) exceeds remaining refundable balance "
                    f"({remaining_refundable_locked}). Cumulative refunds cannot exceed original payment."
                )

            refund = PaymentRefund.objects.create(
                organization=payment_locked.organization,
                payment=payment_locked,
                amount=dec_amount,
                reason=reason,
                status='PROCESSED',
                refund_transaction_id=refund_tx_id,
                processed_by=processed_by
            )

            new_cumulative = cumulative_refunded_locked + dec_amount
            if new_cumulative >= payment_locked.amount:
                payment_locked.status = 'REFUNDED'
            else:
                payment_locked.status = 'PARTIALLY_REFUNDED'
            payment_locked.save(update_fields=['status', 'updated_at'])

            folio_locked.recalculate_balance()

            if folio_locked.reservation:
                res_paid = quantize_money(folio_locked.reservation.paid_amount or '0.00', folio_locked.currency)
                folio_locked.reservation.paid_amount = max(
                    Decimal('0.00'),
                    quantize_money(res_paid - dec_amount, folio_locked.currency),
                )
                folio_locked.reservation.save(update_fields=['paid_amount', 'updated_at'])

            emit_audit_event(
                action='PAYMENT_REFUNDED',
                resource_type='PaymentRefund',
                resource_id=refund.id,
                actor=processed_by,
                organization=payment_locked.organization,
                metadata={'amount': str(dec_amount), 'payment_id': str(payment_locked.id), 'reason': reason},
            )

        caller_payment.status = payment_locked.status
        caller_folio.total_charges = folio_locked.total_charges
        caller_folio.total_payments = folio_locked.total_payments
        caller_folio.balance = folio_locked.balance
        caller_folio.status = folio_locked.status
        return refund
