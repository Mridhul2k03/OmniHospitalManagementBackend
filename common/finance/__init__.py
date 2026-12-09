"""
Centralized Decimal monetary arithmetic and currency rounding policy (Segment 09).
Always uses HALF_UP rounding quantized to the currency's minor unit precision.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
from rest_framework.exceptions import ValidationError

ZERO_DECIMAL_CURRENCIES = frozenset({'JPY', 'KRW', 'VND', 'CLP', 'ISK', 'UGX'})
THREE_DECIMAL_CURRENCIES = frozenset({'BHD', 'IQD', 'JOD', 'KWD', 'LYD', 'OMR', 'TND'})


def currency_quantum(currency: str = 'USD') -> Decimal:
    cur = str(currency or 'USD').strip().upper()
    if cur in ZERO_DECIMAL_CURRENCIES:
        return Decimal('1')
    if cur in THREE_DECIMAL_CURRENCIES:
        return Decimal('0.001')
    return Decimal('0.01')


def quantize_money(value: Any, currency: str = 'USD') -> Decimal:
    """Convert any numeric/string value into a currency-quantized Decimal using ROUND_HALF_UP."""
    if value is None or value == '':
        return Decimal('0').quantize(currency_quantum(currency), rounding=ROUND_HALF_UP)
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
        if not dec.is_finite():
            raise InvalidOperation("Non-finite monetary value.")
        return dec.quantize(currency_quantum(currency), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError(f"Invalid monetary amount: {value}") from exc


def assert_positive_money(value: Any, currency: str = 'USD', field_name: str = 'amount') -> Decimal:
    dec = quantize_money(value, currency=currency)
    if dec <= Decimal('0'):
        raise ValidationError(f"{field_name} must be strictly greater than zero.")
    return dec
