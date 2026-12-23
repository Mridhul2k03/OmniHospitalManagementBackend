"""
OTP generation, delivery, and verification services for registration.
Supports both Email (Django mail backend) and Phone (SMS webhook/Twilio or console log in dev).
"""
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import smtplib
import urllib.error
import urllib.parse
import urllib.request
import uuid
from base64 import b64encode
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import APIException, Throttled, ValidationError
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from common.validators import validate_phone_format
from .models import RegistrationOTP, User

logger = logging.getLogger(__name__)

OTP_EXPIRY_SECONDS = int(getattr(settings, 'OTP_EXPIRY_SECONDS', 600))  # 10 minutes
OTP_VERIFICATION_TOKEN_TTL_SECONDS = int(getattr(settings, 'OTP_VERIFICATION_TOKEN_TTL_SECONDS', 900))  # 15 minutes
OTP_RESEND_COOLDOWN_SECONDS = int(getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', 30))


def normalize_phone(raw_phone: str) -> str:
    """Strip formatting characters and validate phone number."""
    return validate_phone_format(raw_phone)


def normalize_target(channel: str = None, email: str = None, phone: str = None):
    """Resolve and normalize the verification channel and target identifier."""
    resolved_channel = (channel or '').strip().lower()
    if not resolved_channel:
        if email and not phone:
            resolved_channel = 'email'
        elif phone and not email:
            resolved_channel = 'phone'
        elif email:
            resolved_channel = 'email'
        else:
            raise ValidationError("Provide either 'email' or 'phone_number' along with verification channel.")

    if resolved_channel == 'email':
        if not email:
            raise ValidationError("Email address is required for email verification.")
        normalized_email = str(email).strip().lower()
        try:
            validate_email(normalized_email)
        except DjangoValidationError:
            raise ValidationError("Enter a valid email address.")
        return 'email', normalized_email

    if resolved_channel == 'phone':
        if not phone:
            raise ValidationError("Phone number is required for phone verification.")
        return 'phone', normalize_phone(phone)

    raise ValidationError("Unsupported verification channel. Use 'email' or 'phone'.")


def mask_target(channel: str, target: str) -> str:
    """Mask email or phone for safe API responses."""
    if channel == 'email' and '@' in target:
        local, domain = target.split('@', 1)
        prefix = local[:2] if len(local) > 2 else local[:1]
        return f"{prefix}***@{domain}"
    if len(target) > 4:
        return f"{target[:2]}***{target[-4:]}"
    return "***"


def _hash_otp(channel: str, target: str, otp_code: str) -> str:
    key = settings.SECRET_KEY.encode('utf-8')
    msg = f"{channel}:{target}:{otp_code}".encode('utf-8')
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def _dispatch_email_otp(email: str, otp_code: str, expiry_minutes: int, purpose: str = 'register'):
    if purpose == 'password_reset':
        subject = "Your Omni HMOS Password Reset Code"
        intro = "Use the verification code below to reset your Omni HMOS account password:"
    else:
        subject = "Your Omni HMOS Verification Code"
        intro = "Your Omni Hospitality Management verification code is:"

    message = (
        f"{intro} {otp_code}\n\n"
        f"This code expires in {expiry_minutes} minutes. "
        f"If you did not request this code, please ignore this email."
    )
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'no-reply@omnihospitality.com')
    send_mail(subject, message, from_email, [email], fail_silently=False)


def _dispatch_sms_otp(phone_number: str, otp_code: str, expiry_minutes: int):
    """Send SMS OTP via Twilio if configured; never write raw OTP codes to application logs."""
    body = f"Your Omni HMOS verification code is {otp_code}. Valid for {expiry_minutes} minutes."
    account_sid = os.environ.get('TWILIO_ACCOUNT_SID', '').strip()
    auth_token = os.environ.get('TWILIO_AUTH_TOKEN', '').strip()
    from_number = os.environ.get('TWILIO_FROM_NUMBER', '').strip()

    if account_sid and auth_token and from_number:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
        payload = urllib.parse.urlencode({
            'To': phone_number,
            'From': from_number,
            'Body': body,
        }).encode('utf-8')
        creds = b64encode(f"{account_sid}:{auth_token}".encode('utf-8')).decode('ascii')
        req = urllib.request.Request(
            url,
            data=payload,
            headers={'Authorization': f'Basic {creds}'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"SMS provider returned status {resp.status}")
        return

    # SECURITY: Log only masked destination metadata — never expose raw OTP values in logs.
    logger.info(
        "[HMOS SMS OTP] Dispatched OTP to %s (expires in %sm)",
        mask_target('phone', phone_number),
        expiry_minutes,
    )


def revoke_user_tokens(user=None, refresh_token_str: str = None, bump_version: bool = True) -> None:
    """
    Revoke a specific refresh token and/or invalidate all outstanding sessions for `user`.
    Bumping `token_version` immediately rejects existing access tokens in CookieOrBearerJWTAuthentication.
    """
    if refresh_token_str:
        try:
            RefreshToken(refresh_token_str).blacklist()
        except TokenError:
            pass

    if user and getattr(user, 'pk', None):
        if bump_version:
            User.objects.filter(pk=user.pk).update(token_version=F('token_version') + 1)
            user.refresh_from_db(fields=['token_version'])

        try:
            from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
            for outstanding in OutstandingToken.objects.filter(user=user):
                BlacklistedToken.objects.get_or_create(token=outstanding)
        except Exception:
            logger.exception("Failed clearing OutstandingToken entries for user %s", user.pk)


class OTPDeliveryError(APIException):
    status_code = 503
    default_detail = "Verification code delivery is temporarily unavailable. Please verify mail/SMS configuration or try again."
    default_code = "otp_delivery_unavailable"


class OTPService:
    """Service layer managing registration OTP lifecycle."""

    @classmethod
    def send_otp(cls, channel: str, target: str, purpose: str = 'register') -> dict:
        if purpose not in ('register', 'password_reset'):
            raise ValidationError("Unsupported OTP purpose. Use 'register' or 'password_reset'.")

        cooldown_seconds = int(getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', OTP_RESEND_COOLDOWN_SECONDS))
        expiry_seconds = int(getattr(settings, 'OTP_EXPIRY_SECONDS', OTP_EXPIRY_SECONDS))

        if purpose == 'register':
            if channel == 'email' and User.objects.filter(email__iexact=target).exists():
                raise ValidationError("A user with this email already exists.")
            if channel == 'phone' and User.objects.filter(phone_number=target).exists():
                raise ValidationError("A user with this phone number already exists.")
        elif purpose == 'password_reset':
            # Anti-enumeration: if no active user matches, return masked success without issuing an OTP
            if channel == 'email':
                active_user = User.objects.filter(email__iexact=target, is_active=True).first()
            else:
                active_user = User.objects.filter(phone_number=target, is_active=True).first()
            if not active_user:
                return {
                    'channel': channel,
                    'target': mask_target(channel, target),
                    'expires_in_seconds': expiry_seconds,
                    'resend_after_seconds': cooldown_seconds,
                }

        now = timezone.now()

        latest = RegistrationOTP.objects.filter(
            channel=channel,
            target=target,
            purpose=purpose,
            is_consumed=False,
        ).order_by('-created_at').first()

        if latest and cooldown_seconds > 0:
            elapsed = (now - latest.created_at).total_seconds()
            if elapsed < cooldown_seconds:
                wait_seconds = max(1, int(cooldown_seconds - elapsed))
                raise Throttled(
                    wait=wait_seconds,
                    detail=f"Please wait {wait_seconds} seconds before requesting another verification code."
                )

        # Wrap invalidation, creation, and dispatch in a transaction so failed delivery does not consume cooldown
        with transaction.atomic():
            RegistrationOTP.objects.filter(
                channel=channel,
                target=target,
                purpose=purpose,
                is_consumed=False,
            ).update(is_consumed=True, consumed_at=now)

            otp_code = f"{secrets.randbelow(900000) + 100000}"
            expiry_minutes = max(1, expiry_seconds // 60)

            RegistrationOTP.objects.create(
                channel=channel,
                target=target,
                purpose=purpose,
                otp_hash=_hash_otp(channel, target, otp_code),
                expires_at=now + timedelta(seconds=expiry_seconds),
            )

            try:
                if channel == 'email':
                    _dispatch_email_otp(target, otp_code, expiry_minutes, purpose=purpose)
                else:
                    _dispatch_sms_otp(target, otp_code, expiry_minutes)
            except (OSError, smtplib.SMTPException, urllib.error.URLError, RuntimeError) as exc:
                logger.error(
                    "Failed dispatching %s OTP to %s: %s",
                    channel,
                    mask_target(channel, target),
                    type(exc).__name__,
                )
                raise OTPDeliveryError() from exc

        return {
            'channel': channel,
            'target': mask_target(channel, target),
            'expires_in_seconds': expiry_seconds,
            'resend_after_seconds': cooldown_seconds,
        }

    @classmethod
    def verify_otp(cls, channel: str, target: str, otp_code: str, purpose: str = 'register') -> RegistrationOTP:
        code = str(otp_code or '').strip()
        if not re.match(r'^\d{6}$', code):
            raise ValidationError("OTP must be a valid 6-digit code.")

        now = timezone.now()
        error_message = None
        verified_record = None

        with transaction.atomic():
            record = (
                RegistrationOTP.objects.select_for_update()
                .filter(
                    channel=channel,
                    target=target,
                    purpose=purpose,
                    is_consumed=False,
                    is_verified=False,
                )
                .order_by('-created_at')
                .first()
            )

            if not record:
                error_message = "No active verification code found. Please request a new code."
            elif record.expires_at <= now:
                record.is_consumed = True
                record.consumed_at = now
                record.save(update_fields=['is_consumed', 'consumed_at'])
                error_message = "Verification code has expired. Please request a new code."
            elif record.attempts >= record.max_attempts:
                record.is_consumed = True
                record.consumed_at = now
                record.save(update_fields=['is_consumed', 'consumed_at'])
                error_message = "Maximum verification attempts exceeded. Please request a new code."
            else:
                expected_hash = _hash_otp(channel, target, code)
                if not hmac.compare_digest(record.otp_hash, expected_hash):
                    record.attempts += 1
                    if record.attempts >= record.max_attempts:
                        record.is_consumed = True
                        record.consumed_at = now
                        record.save(update_fields=['attempts', 'is_consumed', 'consumed_at'])
                        error_message = "Invalid verification code. Maximum attempts exceeded; request a new code."
                    else:
                        record.save(update_fields=['attempts'])
                        remaining = record.max_attempts - record.attempts
                        error_message = f"Invalid verification code. {remaining} attempt(s) remaining."
                else:
                    record.is_verified = True
                    record.verified_at = now
                    record.verification_token = uuid.uuid4()
                    record.save(update_fields=['is_verified', 'verified_at', 'verification_token'])
                    verified_record = record

        if error_message:
            raise ValidationError(error_message)
        return verified_record

    @classmethod
    @transaction.atomic
    def consume_registration_verification(
        cls,
        email: str = None,
        phone_number: str = None,
        verification_token: str = None,
        otp: str = None,
        otp_channel: str = None,
    ):
        """
        Validates and consumes OTP verification during user registration.
        Supports either a pre-verified `verification_token` or inline `otp`.
        Returns (email_verified: bool, phone_verified: bool).
        """
        now = timezone.now()
        norm_email = str(email).strip().lower() if email else ''
        norm_phone = normalize_phone(phone_number) if phone_number else ''

        if verification_token:
            try:
                token_uuid = uuid.UUID(str(verification_token).strip())
            except (ValueError, TypeError):
                raise ValidationError("Invalid verification_token format.")

            record = (
                RegistrationOTP.objects.select_for_update()
                .filter(
                    verification_token=token_uuid,
                    purpose='register',
                    is_verified=True,
                    is_consumed=False,
                )
                .first()
            )
            if not record:
                raise ValidationError("Invalid or already used verification token.")

            ttl = int(getattr(settings, 'OTP_VERIFICATION_TOKEN_TTL_SECONDS', OTP_VERIFICATION_TOKEN_TTL_SECONDS))
            if not record.verified_at or (now - record.verified_at).total_seconds() > ttl:
                record.is_consumed = True
                record.consumed_at = now
                record.save(update_fields=['is_consumed', 'consumed_at'])
                raise ValidationError("Verification session expired. Please verify your email or phone again.")

            if record.channel == 'email' and record.target != norm_email:
                raise ValidationError("Email address does not match the verified email.")
            if record.channel == 'phone' and record.target != norm_phone:
                raise ValidationError("Phone number does not match the verified phone number.")

            record.is_consumed = True
            record.consumed_at = now
            record.save(update_fields=['is_consumed', 'consumed_at'])
            return record.channel == 'email', record.channel == 'phone'

        if otp:
            channel, target = normalize_target(
                channel=otp_channel,
                email=norm_email or None,
                phone=norm_phone or None,
            )
            record = cls.verify_otp(channel=channel, target=target, otp_code=otp, purpose='register')
            record.is_consumed = True
            record.consumed_at = now
            record.save(update_fields=['is_consumed', 'consumed_at'])
            return channel == 'email', channel == 'phone'

        raise ValidationError(
            "OTP verification is required. Verify your email or phone first and provide 'verification_token' or 'otp'."
        )

    @classmethod
    @transaction.atomic
    def consume_password_reset_verification(
        cls,
        email: str = None,
        phone_number: str = None,
        verification_token: str = None,
        otp: str = None,
        otp_channel: str = None,
    ) -> User:
        """Validate & consume a single-use password-reset OTP or token and return active User."""
        now = timezone.now()
        norm_email = str(email).strip().lower() if email else ''
        norm_phone = normalize_phone(phone_number) if phone_number else ''

        if verification_token:
            try:
                token_uuid = uuid.UUID(str(verification_token).strip())
            except (ValueError, TypeError):
                raise ValidationError("Invalid verification_token format.")

            record = (
                RegistrationOTP.objects.select_for_update()
                .filter(
                    verification_token=token_uuid,
                    purpose='password_reset',
                    is_verified=True,
                    is_consumed=False,
                )
                .first()
            )
            if not record:
                raise ValidationError("Invalid or already used verification token.")

            ttl = int(getattr(settings, 'OTP_VERIFICATION_TOKEN_TTL_SECONDS', OTP_VERIFICATION_TOKEN_TTL_SECONDS))
            if not record.verified_at or (now - record.verified_at).total_seconds() > ttl:
                record.is_consumed = True
                record.consumed_at = now
                record.save(update_fields=['is_consumed', 'consumed_at'])
                raise ValidationError("Verification session expired. Please request a new reset code.")

            if record.channel == 'email' and norm_email and record.target != norm_email:
                raise ValidationError("Email address does not match the verification session.")
            if record.channel == 'phone' and norm_phone and record.target != norm_phone:
                raise ValidationError("Phone number does not match the verification session.")

            channel, target = record.channel, record.target
            record.is_consumed = True
            record.consumed_at = now
            record.save(update_fields=['is_consumed', 'consumed_at'])
        elif otp:
            channel, target = normalize_target(
                channel=otp_channel,
                email=norm_email or None,
                phone=norm_phone or None,
            )
            record = cls.verify_otp(channel=channel, target=target, otp_code=otp, purpose='password_reset')
            record.is_consumed = True
            record.consumed_at = now
            record.save(update_fields=['is_consumed', 'consumed_at'])
        else:
            raise ValidationError("Provide a valid 'otp' or 'verification_token' to confirm password reset.")

        if channel == 'email':
            user = User.objects.filter(email__iexact=target, is_active=True).first()
        else:
            user = User.objects.filter(phone_number=target, is_active=True).first()

        if not user:
            raise ValidationError("No active account matches the verified contact target.")
        return user
