"""
Payment processing and reconciliation services.
"""
import uuid
from decimal import Decimal
from django.db import transaction, models
from rest_framework.exceptions import ValidationError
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
        dec_amount = Decimal(str(amount))
        if dec_amount <= Decimal('0.00'):
            raise ValidationError("Payment amount must be greater than zero.")

        # Idempotency check
        if idempotency_key:
            existing = Payment.objects.filter(
                property=folio.property,
                idempotency_key=idempotency_key
            ).first()
            if existing:
                return existing

        if not transaction_id:
            transaction_id = f"TXN-{uuid.uuid4().hex[:10].upper()}"

        with transaction.atomic():
            payment = Payment.objects.create(
                organization=folio.organization,
                property=folio.property,
                folio=folio,
                reservation=folio.reservation,
                guest=folio.guest,
                amount=dec_amount,
                currency=folio.currency,
                payment_method=payment_method,
                gateway=gateway,
                status='PAID',
                transaction_id=transaction_id,
                idempotency_key=idempotency_key or '',
                gateway_payload=gateway_payload or {},
                recorded_by=recorded_by
            )

            folio.recalculate_balance()

            if folio.reservation:
                current_paid = Decimal(str(folio.reservation.paid_amount or '0.00'))
                folio.reservation.paid_amount = current_paid + dec_amount
                folio.reservation.save(update_fields=['paid_amount', 'updated_at'])

        return payment

    @classmethod
    def process_refund(cls, payment, amount, reason, processed_by=None):
        dec_amount = Decimal(str(amount))
        if dec_amount <= Decimal('0.00'):
            raise ValidationError("Refund amount must be greater than zero.")

        # Calculate cumulative refunded amount for this payment
        cumulative_refunded = payment.refunds.aggregate(
            total=models.Sum('amount')
        )['total'] or Decimal('0.00')

        remaining_refundable = payment.amount - cumulative_refunded

        if dec_amount > remaining_refundable:
            raise ValidationError(
                f"Refund amount ({dec_amount}) exceeds remaining refundable balance "
                f"({remaining_refundable}). Cumulative refunds cannot exceed original payment."
            )

        refund_tx_id = f"REF-{uuid.uuid4().hex[:10].upper()}"

        with transaction.atomic():
            # Use select_for_update to prevent concurrent refund race conditions
            payment_locked = Payment.objects.select_for_update().get(pk=payment.pk)

            # Re-validate after lock
            cumulative_refunded_locked = payment_locked.refunds.aggregate(
                total=models.Sum('amount')
            )['total'] or Decimal('0.00')
            remaining_refundable_locked = payment_locked.amount - cumulative_refunded_locked

            if dec_amount > remaining_refundable_locked:
                raise ValidationError(
                    f"Refund amount ({dec_amount}) exceeds remaining refundable balance "
                    f"({remaining_refundable_locked}). Concurrent refund detected."
                )

            refund = PaymentRefund.objects.create(
                organization=payment.organization,
                payment=payment_locked,
                amount=dec_amount,
                reason=reason,
                status='PROCESSED',
                refund_transaction_id=refund_tx_id,
                processed_by=processed_by
            )

            # Update payment status based on cumulative refunds
            new_cumulative = cumulative_refunded_locked + dec_amount
            if new_cumulative >= payment_locked.amount:
                payment_locked.status = 'REFUNDED'
            else:
                payment_locked.status = 'PARTIALLY_REFUNDED'
            payment_locked.save(update_fields=['status', 'updated_at'])

            payment_locked.folio.recalculate_balance()

            if payment_locked.folio.reservation:
                res_paid = Decimal(str(payment_locked.folio.reservation.paid_amount or '0.00'))
                payment_locked.folio.reservation.paid_amount = max(
                    Decimal('0.00'),
                    res_paid - dec_amount
                )
                payment_locked.folio.reservation.save(update_fields=['paid_amount', 'updated_at'])

        return refund
