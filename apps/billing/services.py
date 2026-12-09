"""
Billing & Unified Folio services (Segment 09).
Provides Decimal currency quantization, row locking, idempotency,
controlled department charge routing, adjustments/discounts, voiding,
and persisted invoice generation.
"""
import uuid
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from common.auditing import emit_audit_event
from common.finance import assert_positive_money, quantize_money
from common.tenancy.access import filter_queryset_by_property_scope
from .models import Folio, ChargeEvent, Invoice

VALID_CHARGE_SOURCES = frozenset(choice[0] for choice in ChargeEvent.SOURCE_CHOICES)
CREDIT_OR_ADJUSTMENT_SOURCES = frozenset({'DISCOUNT', 'ADJUSTMENT'})


def _sync_folio_fields(target_folio, locked_folio):
    target_folio.total_charges = locked_folio.total_charges
    target_folio.total_payments = locked_folio.total_payments
    target_folio.balance = locked_folio.balance
    target_folio.status = locked_folio.status


class FolioService:
    @classmethod
    def generate_folio_number(cls, property_code):
        short_id = uuid.uuid4().hex[:6].upper()
        return f"FOL-{property_code}-{short_id}"

    @classmethod
    def generate_invoice_number(cls, property_code):
        short_id = uuid.uuid4().hex[:8].upper()
        return f"INV-{property_code}-{short_id}"

    @classmethod
    def get_or_create_folio(cls, reservation):
        """Retrieves or initializes the primary folio for a reservation."""
        currency = reservation.currency or 'USD'
        total_amount = quantize_money(reservation.total_amount, currency)
        paid_amount = quantize_money(reservation.paid_amount, currency)
        balance = quantize_money(total_amount - paid_amount, currency)

        with transaction.atomic():
            folio, created = Folio.objects.get_or_create(
                reservation=reservation,
                defaults={
                    'organization': reservation.organization,
                    'property': reservation.property,
                    'guest': reservation.guest,
                    'folio_number': cls.generate_folio_number(reservation.property.code),
                    'status': 'OPEN',
                    'total_charges': total_amount,
                    'total_payments': paid_amount,
                    'balance': balance,
                    'currency': currency,
                }
            )
            if created:
                ChargeEvent.objects.create(
                    organization=reservation.organization,
                    property=reservation.property,
                    folio=folio,
                    reservation=reservation,
                    guest=reservation.guest,
                    event_id=f"EVT-ROOM-{uuid.uuid4().hex[:8].upper()}",
                    idempotency_key=f"init-room-rate-{reservation.id}",
                    source='ROOM_RATE',
                    description=f"Room Charges ({reservation.total_nights} nights)",
                    amount=total_amount,
                    tax_amount=quantize_money('0.00', currency),
                    total_amount=total_amount,
                    status='POSTED'
                )
        return folio

    @classmethod
    def close_folio(cls, folio):
        """Closes folio only if balance is completely settled."""
        caller_folio = folio
        with transaction.atomic():
            locked = Folio.objects.select_for_update().get(pk=folio.pk)
            locked.recalculate_balance()
            if locked.balance > Decimal('0.00'):
                raise ValidationError(
                    f"Cannot close folio with outstanding balance: {locked.balance} {locked.currency}."
                )
            locked.status = 'CLOSED'
            locked.save(update_fields=['status', 'updated_at'])
        _sync_folio_fields(caller_folio, locked)
        return caller_folio

    @classmethod
    def generate_invoice(cls, folio, due_date=None, actor=None) -> Invoice:
        """Persist a formal Invoice snapshot for POSTED ChargeEvents on `folio`."""
        with transaction.atomic():
            locked = Folio.objects.select_for_update().get(pk=folio.pk)
            locked.recalculate_balance()

            posted = locked.charge_events.filter(status='POSTED')
            raw_subtotal = sum((c.amount for c in posted), Decimal('0.00'))
            raw_tax = sum((c.tax_amount for c in posted), Decimal('0.00'))
            subtotal = max(Decimal('0.00'), quantize_money(raw_subtotal, locked.currency))
            tax = max(Decimal('0.00'), quantize_money(raw_tax, locked.currency))
            total = max(Decimal('0.00'), quantize_money(subtotal + tax, locked.currency))

            invoice = Invoice.objects.create(
                organization=locked.organization,
                property=locked.property,
                folio=locked,
                invoice_number=cls.generate_invoice_number(locked.property.code),
                due_date=due_date or (timezone.now().date() + timedelta(days=7)),
                subtotal=subtotal,
                tax=tax,
                total=total,
            )
            emit_audit_event(
                action='INVOICE_GENERATED',
                resource_type='Invoice',
                resource_id=invoice.id,
                actor=actor,
                organization=locked.organization,
                metadata={
                    'invoice_number': invoice.invoice_number,
                    'folio_id': str(locked.id),
                    'total': str(total),
                    'currency': locked.currency,
                },
            )
        return invoice


class ChargeEventService:
    @classmethod
    def post_charge_event(
        cls,
        folio,
        source,
        description,
        amount,
        tax_amount=Decimal('0.00'),
        outlet_code='',
        room=None,
        posted_by=None,
        idempotency_key=None,
        reference_event=None,
    ):
        source_code = str(source or 'OTHER').upper()
        if source_code not in VALID_CHARGE_SOURCES:
            raise ValidationError(f"Unsupported charge source '{source}'.")

        if not idempotency_key:
            idempotency_key = f"evt-{uuid.uuid4().hex}"

        currency = getattr(folio, 'currency', 'USD')
        dec_amount = quantize_money(amount, currency)
        dec_tax = quantize_money(tax_amount, currency)

        if source_code == 'DISCOUNT':
            # Discounts always post as negative credits regardless of caller sign
            if dec_amount == Decimal('0'):
                raise ValidationError("Discount amount must be non-zero.")
            if dec_amount > Decimal('0'):
                dec_amount = -dec_amount
            dec_tax = quantize_money(-abs(dec_tax), currency) if dec_tax != Decimal('0') else dec_tax
        elif source_code == 'ADJUSTMENT':
            if dec_amount == Decimal('0') and dec_tax == Decimal('0'):
                raise ValidationError("Adjustment amount must be non-zero.")
        else:
            if dec_amount <= Decimal('0'):
                raise ValidationError("Charge amount must be strictly greater than zero.")
            if dec_tax < Decimal('0'):
                raise ValidationError("Tax amount cannot be negative.")

        total_amount = quantize_money(dec_amount + dec_tax, currency)

        caller_folio = folio
        with transaction.atomic():
            locked_folio = Folio.objects.select_for_update().get(pk=folio.pk)

            # Idempotency check under row lock
            existing = ChargeEvent.objects.filter(
                property=locked_folio.property,
                idempotency_key=idempotency_key
            ).first()
            if existing:
                return existing

            if locked_folio.status in ('CLOSED', 'SUSPENDED'):
                raise ValidationError(
                    f"Cannot post charge events to a {locked_folio.status} folio."
                )

            if room is not None and room.property_id != locked_folio.property_id:
                raise PermissionDenied("Room does not belong to the folio's property.")

            if reference_event is not None and reference_event.folio_id != locked_folio.id:
                raise ValidationError("Referenced charge event must belong to the same folio.")

            event_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
            event = ChargeEvent.objects.create(
                organization=locked_folio.organization,
                property=locked_folio.property,
                folio=locked_folio,
                reservation=locked_folio.reservation,
                guest=locked_folio.guest,
                room=room,
                event_id=event_id,
                idempotency_key=idempotency_key,
                source=source_code,
                outlet_code=outlet_code or '',
                description=description,
                amount=dec_amount,
                tax_amount=dec_tax,
                total_amount=total_amount,
                status='POSTED',
                posted_by=posted_by,
                reference_event=reference_event,
            )
            locked_folio.recalculate_balance()
            emit_audit_event(
                action='CHARGE_POSTED',
                resource_type='ChargeEvent',
                resource_id=event.id,
                actor=posted_by,
                organization=locked_folio.organization,
                metadata={
                    'event_id': event.event_id,
                    'source': source_code,
                    'total_amount': str(total_amount),
                    'currency': currency,
                },
            )

        _sync_folio_fields(caller_folio, locked_folio)
        return event

    @classmethod
    def post_discount(cls, folio, amount, reason, posted_by=None, reference_event=None, idempotency_key=None):
        return cls.post_charge_event(
            folio=folio,
            source='DISCOUNT',
            description=f"Discount: {reason}",
            amount=amount,
            tax_amount=Decimal('0.00'),
            posted_by=posted_by,
            idempotency_key=idempotency_key,
            reference_event=reference_event,
        )

    @classmethod
    def post_adjustment(cls, folio, amount, reason, tax_amount=Decimal('0.00'), posted_by=None, reference_event=None, idempotency_key=None):
        return cls.post_charge_event(
            folio=folio,
            source='ADJUSTMENT',
            description=f"Adjustment: {reason}",
            amount=amount,
            tax_amount=tax_amount,
            posted_by=posted_by,
            idempotency_key=idempotency_key,
            reference_event=reference_event,
        )

    @classmethod
    def void_charge_event(cls, charge_event, void_reason, voided_by=None):
        """Voids a posted charge event on an open/settled folio with mandatory audit reason."""
        if not void_reason or not void_reason.strip():
            raise ValidationError("A void reason is required for audit compliance.")

        caller_event = charge_event
        caller_folio = charge_event.folio
        with transaction.atomic():
            locked_event = ChargeEvent.objects.select_for_update().get(pk=charge_event.pk)
            locked_folio = Folio.objects.select_for_update().get(pk=locked_event.folio_id)

            if locked_folio.status == 'CLOSED':
                raise ValidationError(
                    "Cannot void charges on a CLOSED folio; issue an adjustment or refund instead."
                )
            if locked_event.status != 'POSTED':
                raise ValidationError(
                    f"Cannot void charge with status '{locked_event.status}'. Only POSTED charges can be voided."
                )

            locked_event.status = 'VOIDED'
            locked_event.save(update_fields=['status', 'updated_at'])

            locked_folio.recalculate_balance()

            emit_audit_event(
                action='CHARGE_VOIDED',
                resource_type='ChargeEvent',
                resource_id=locked_event.id,
                actor=voided_by,
                organization=locked_event.organization,
                metadata={'event_id': locked_event.event_id, 'reason': void_reason},
            )

        caller_event.status = 'VOIDED'
        _sync_folio_fields(caller_folio, locked_folio)
        return caller_event


class DepartmentBillingService:
    """Controlled billing entry point required for all operational hotel departments."""

    DEPARTMENT_TO_SOURCE = {
        'room': 'ROOM_RATE',
        'dining': 'POS_RESTAURANT',
        'room_service': 'ROOM_SERVICE',
        'spa': 'SPA',
        'transport': 'TRANSPORT',
        'banquet': 'BANQUET',
        'events': 'BANQUET',
        'laundry': 'LAUNDRY',
        'minibar': 'MINIBAR',
        'activities': 'ACTIVITIES',
        'damage': 'DAMAGE',
        'tax': 'TAX',
        'discount': 'DISCOUNT',
        'adjustment': 'ADJUSTMENT',
    }

    @classmethod
    def resolve_open_folio(cls, user, room_number=None, folio_id=None, property_obj=None):
        folio_qs = Folio.objects.for_user(user).filter(status__in=('OPEN', 'SETTLED'))
        if folio_id:
            folio = folio_qs.filter(id=folio_id).first()
            if folio:
                return folio

        if room_number:
            from apps.rooms.models import Room
            room_qs = filter_queryset_by_property_scope(
                Room.objects.select_related('property'),
                user,
                property_field='property',
            ).filter(room_number=room_number)
            if property_obj is not None:
                room_qs = room_qs.filter(property=property_obj)
            room = room_qs.first()
            if room:
                folio = folio_qs.filter(
                    reservation__reservation_rooms__allocated_room=room,
                    status='OPEN',
                ).first()
                if not folio:
                    folio = folio_qs.filter(property=room.property, status='OPEN').first()
                if folio:
                    return folio

        return None

    @classmethod
    def post_department_charge(
        cls,
        folio,
        department: str,
        description: str,
        amount,
        tax_amount=Decimal('0.00'),
        outlet_code: str = '',
        room=None,
        posted_by=None,
        idempotency_key=None,
    ):
        dept_key = str(department or 'other').strip().lower()
        source = cls.DEPARTMENT_TO_SOURCE.get(dept_key, 'OTHER')
        return ChargeEventService.post_charge_event(
            folio=folio,
            source=source,
            description=description,
            amount=amount,
            tax_amount=tax_amount,
            outlet_code=outlet_code or dept_key.upper(),
            room=room,
            posted_by=posted_by,
            idempotency_key=idempotency_key,
        )
