"""OTA Channel configuration, room/rate mapping, and external integration adapter boundary."""
import uuid
from decimal import Decimal
from django.db import transaction
from django.utils.text import slugify
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from apps.rooms.models import RatePlan, RoomType
from ..models import ChannelMapping, OTAChannel
from .base import parse_decimal, require_authorized_property


class ExternalIntegrationNotConfiguredError(APIException):
    status_code = 501
    default_detail = (
        "External OTA synchronization adapter is not configured. "
        "Channel and room/rate mappings are persisted locally only."
    )
    default_code = 'EXTERNAL_INTEGRATION_NOT_CONFIGURED'


class ExternalOTAAdapterInterface:
    """
    Abstract integration boundary separating local OTA configuration from real external provider SDKs/APIs.
    Subclasses must perform verified outbound API calls and must never simulate success.
    """
    provider_code: str = ''

    def push_inventory_and_rates(self, channel: OTAChannel) -> dict:
        raise ExternalIntegrationNotConfiguredError(
            f"External adapter for '{channel.channel_name}' is not configured or verified."
        )


def get_external_ota_adapter(provider_code: str):
    """Registry lookup for verified external OTA connectors. Currently none are verified/enabled."""
    return None


class ChannelConfigurationService:
    """Manages local OTA channel records and PMS property/room-type/rate-plan mappings."""

    ALLOWED_CONFIG_STATUSES = {'configured', 'active', 'paused', 'inactive', 'disabled'}

    @classmethod
    @transaction.atomic
    def create_channel(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for OTA channel configuration.")

        channel_name = (data.get("channelName") or "OTA Channel").strip()
        provider_code = (data.get("providerCode") or slugify(channel_name))[:64]
        req_status = str(data.get("status", "configured")).lower()
        # Prevent callers from creating a channel pre-marked 'synced' without verified external sync
        if req_status == 'synced':
            req_status = 'configured'
        if req_status not in cls.ALLOWED_CONFIG_STATUSES:
            raise ValidationError(f"Unsupported channel configuration status '{req_status}'.")

        channel = OTAChannel.objects.create(
            organization=organization,
            property=prop,
            channel_name=channel_name,
            provider_code=provider_code,
            is_enabled=bool(data.get("isEnabled", True)),
            status=req_status,
            configuration_notes=data.get("configurationNotes", ""),
        )
        return channel

    @classmethod
    @transaction.atomic
    def update_channel(cls, channel, data):
        locked = OTAChannel.objects.select_for_update().get(pk=channel.pk)
        if "channelName" in data:
            locked.channel_name = data["channelName"].strip()
        if "providerCode" in data:
            locked.provider_code = slugify(data["providerCode"])[:64]
        if "isEnabled" in data:
            locked.is_enabled = bool(data["isEnabled"])
        if "status" in data:
            req_status = str(data["status"]).lower()
            if req_status == 'synced':
                raise ValidationError("Channel status 'synced' can only be set by a verified external adapter.")
            if req_status not in cls.ALLOWED_CONFIG_STATUSES:
                raise ValidationError(f"Unsupported channel configuration status '{req_status}'.")
            locked.status = req_status
        if "configurationNotes" in data:
            locked.configuration_notes = data["configurationNotes"]
        locked.save()
        return locked

    @classmethod
    @transaction.atomic
    def create_mapping(cls, organization, user, channel_id, data, request=None):
        ch = None
        if channel_id:
            try:
                cid = uuid.UUID(str(channel_id))
                ch = OTAChannel.objects.for_user(user).filter(id=cid).first()
            except (ValueError, TypeError):
                ch = None
        if not ch:
            ch = OTAChannel.objects.for_user(user).first()
        if not ch:
            prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
            if not prop:
                raise ValidationError("No authorized property found for OTA channel mapping.")
            ch = OTAChannel.objects.create(
                organization=organization,
                property=prop,
                channel_name=data.get("channelName", "Booking.com"),
                provider_code=slugify(data.get("channelName", "booking-com"))[:64],
                status='configured',
            )

        effective_prop = ch.property
        raw_rt_id = str(data.get("pmsRoomTypeId", "")).strip()
        pms_name = data.get("pmsName", "")
        if raw_rt_id:
            try:
                rt_uuid = uuid.UUID(raw_rt_id)
                rt = RoomType.objects.select_related('property').filter(id=rt_uuid).first()
                if rt:
                    if rt.property.organization_id != organization.id or (
                        effective_prop and rt.property_id != effective_prop.id
                    ):
                        raise PermissionDenied("PMS room type belongs to a different property or organization.")
                    if not pms_name:
                        pms_name = rt.name
            except (ValueError, TypeError):
                pass

        raw_rp_id = str(data.get("pmsRatePlanId", "")).strip()
        if raw_rp_id:
            try:
                rp_uuid = uuid.UUID(raw_rp_id)
                rp = RatePlan.objects.select_related('property').filter(id=rp_uuid).first()
                if rp:
                    if rp.property.organization_id != organization.id or (
                        effective_prop and rp.property_id != effective_prop.id
                    ):
                        raise PermissionDenied("PMS rate plan belongs to a different property or organization.")
            except (ValueError, TypeError):
                pass

        rate_mult = parse_decimal(data.get("rateMultiplier", "1.00"), field_name="rateMultiplier")
        if rate_mult <= Decimal("0.00"):
            raise ValidationError("rateMultiplier must be greater than zero.")

        mapping = ChannelMapping.objects.create(
            organization=organization,
            property=effective_prop,
            channel=ch,
            pms_room_type_id=raw_rt_id,
            pms_name=pms_name or "Standard Room",
            ota_room_code=data.get("otaRoomCode", "OTA-CODE"),
            pms_rate_plan_id=raw_rp_id,
            ota_rate_code=data.get("otaRateCode", ""),
            rate_multiplier=rate_mult,
            status=str(data.get("status", "active")).lower(),
        )
        ch.synced_room_types_count = ch.mappings.filter(status='active').count()
        ch.save(update_fields=['synced_room_types_count', 'updated_at'])
        return mapping

    @classmethod
    def trigger_external_sync(cls, user, property_id=None):
        """
        Invoke external OTA adapters when verified & configured.
        Never simulates fake external sync success.
        """
        qs = OTAChannel.objects.for_user(user).filter(is_enabled=True)
        if property_id:
            qs = qs.filter(property_id=property_id)

        channels = list(qs)
        if not channels:
            raise ExternalIntegrationNotConfiguredError(
                "No enabled OTA channels or verified external integration adapters are configured."
            )

        for ch in channels:
            adapter = get_external_ota_adapter(ch.provider_code)
            if adapter is None:
                emit_audit_event(
                    action='OTA_SYNC_UNCONFIGURED',
                    resource_type='OTAChannel',
                    resource_id=ch.id,
                    actor=user,
                    organization=ch.organization,
                    metadata={'channel_name': ch.channel_name, 'provider_code': ch.provider_code},
                )
                raise ExternalIntegrationNotConfiguredError(
                    f"External OTA integration for '{ch.channel_name}' is not configured. "
                    "Simulated sync is disabled; mappings remain persisted locally."
                )
            adapter.push_inventory_and_rates(ch)

        return []
