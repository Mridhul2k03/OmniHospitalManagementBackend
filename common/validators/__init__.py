"""Shared input validation utilities."""
import re
import uuid
from decimal import Decimal, InvalidOperation
from rest_framework.exceptions import ValidationError


def is_valid_uuid(value) -> bool:
    """Return True if value is a valid UUID string or object."""
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def validate_phone_format(raw_phone: str) -> str:
    """Normalize and validate an international or local phone number."""
    if not raw_phone:
        return ''
    cleaned = re.sub(r'[\s\-\(\)\.]', '', str(raw_phone).strip())
    if not re.match(r'^\+?\d{7,15}$', cleaned):
        raise ValidationError("Enter a valid phone number (7 to 15 digits, optional leading +).")
    return cleaned


def validate_positive_decimal(value, field_name: str = "amount") -> Decimal:
    """Validate that a numeric value parses as a strictly positive Decimal."""
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(f"{field_name} must be a valid decimal number.")
    if dec <= Decimal('0.00'):
        raise ValidationError(f"{field_name} must be greater than zero.")
    return dec


def validate_non_negative_decimal(value, field_name: str = "amount") -> Decimal:
    """Validate that a numeric value parses as a non-negative Decimal."""
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(f"{field_name} must be a valid decimal number.")
    if dec < Decimal('0.00'):
        raise ValidationError(f"{field_name} cannot be negative.")
    return dec


def validate_date_range(start_date, end_date, start_label: str = "check_in", end_label: str = "check_out"):
    """Validate that end_date is strictly after start_date."""
    if not start_date or not end_date:
        raise ValidationError(f"{start_label} and {end_label} are required.")
    if end_date <= start_date:
        raise ValidationError(f"{end_label} must be strictly after {start_label}.")

