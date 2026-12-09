"""Backward-compatible serializer re-exports for consolidated sub-domains."""
from .maintenance import serialize_maintenance_ticket  # noqa: F401
from .transport import serialize_transport_trip  # noqa: F401
from .security_cloakroom import serialize_gate_log, serialize_cloakroom_ticket  # noqa: F401
from .inventory import serialize_stock_item, serialize_purchase_order  # noqa: F401
from .spa_banquets import (  # noqa: F401
    serialize_spa_service,
    serialize_spa_appointment,
    serialize_banquet_venue,
    serialize_banquet_event,
)
from .channels_hr import (  # noqa: F401
    serialize_ota_channel,
    serialize_channel_mapping,
    serialize_staff_attendance,
)
