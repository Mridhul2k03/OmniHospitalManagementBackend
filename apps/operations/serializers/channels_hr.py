"""OTA Channels and Human Resources serializers with employee PII protection."""
from ..models import ChannelMapping, OTAChannel, StaffAttendance


EMPLOYEE_PII_ROLES = frozenset({
    'SUPER_ADMIN',
    'ORG_ADMIN',
    'CEO',
    'PRESIDENT',
    'VICE_PRESIDENT',
    'OPERATIONS_DIRECTOR',
    'PROPERTY_MANAGER',
    'HR',
})


def _can_view_employee_pii(viewer) -> bool:
    if viewer is None or getattr(viewer, 'is_superuser', False):
        return True
    return getattr(viewer, 'role', '') in EMPLOYEE_PII_ROLES


def _mask_name(value: str) -> str:
    if not value:
        return ''
    return ' '.join(f"{p[0]}***" for p in value.strip().split() if p)


def serialize_ota_channel(ch: OTAChannel) -> dict:
    return {
        "id": str(ch.id),
        "propertyId": str(ch.property_id) if ch.property_id else None,
        "channelName": ch.channel_name,
        "providerCode": ch.provider_code,
        "isEnabled": ch.is_enabled,
        "status": ch.status,
        "externalIntegrationConfigured": False,
        "lastSyncAt": ch.last_sync_at,
        "syncedRoomTypesCount": ch.synced_room_types_count,
        "pendingErrorsCount": ch.pending_errors_count,
    }


def serialize_channel_mapping(m: ChannelMapping) -> dict:
    return {
        "id": str(m.id),
        "propertyId": str(m.property_id) if m.property_id else (str(m.channel.property_id) if m.channel_id and m.channel.property_id else None),
        "channelId": str(m.channel_id),
        "pmsRoomTypeId": m.pms_room_type_id,
        "pmsName": m.pms_name,
        "otaRoomCode": m.ota_room_code,
        "pmsRatePlanId": m.pms_rate_plan_id,
        "otaRateCode": m.ota_rate_code,
        "rateMultiplier": float(m.rate_multiplier),
        "status": m.status,
    }


def serialize_staff_attendance(s: StaffAttendance, viewer=None) -> dict:
    can_pii = _can_view_employee_pii(viewer)
    return {
        "id": str(s.id),
        "propertyId": str(s.property_id) if s.property_id else None,
        "userId": str(s.user_id) if (s.user_id and can_pii) else None,
        "name": s.name if can_pii else _mask_name(s.name),
        "department": s.department,
        "role": s.role,
        "shift": s.shift,
        "attendanceDate": s.attendance_date.isoformat() if s.attendance_date else None,
        "clockInTime": s.clock_in_time,
        "clockOutTime": s.clock_out_time,
        "status": s.status,
    }
