"""Operations serializers package re-exporting all sub-domain serializers."""
from .dining import (
    serialize_dining_table,
    serialize_menu_item,
    serialize_dining_order_item,
    serialize_dining_order,
)
from .kitchen import (
    serialize_kitchen_station,
    serialize_kot_item,
    serialize_kot_ticket,
)
from .housekeeping import serialize_housekeeping_task, serialize_lost_found
from .maintenance import serialize_maintenance_ticket
from .transport import (
    serialize_transport_vehicle,
    serialize_transport_driver,
    serialize_transport_trip,
)
from .security_cloakroom import (
    serialize_gate_log,
    serialize_cloakroom_section,
    serialize_cloakroom_slot,
    serialize_cloakroom_ticket,
)
from .inventory import (
    serialize_stock_item,
    serialize_stock_movement,
    serialize_purchase_order,
)
from .spa_banquets import (
    serialize_spa_service,
    serialize_spa_appointment,
    serialize_banquet_venue,
    serialize_banquet_event,
)
from .channels_hr import (
    serialize_ota_channel,
    serialize_channel_mapping,
    serialize_staff_attendance,
)

__all__ = [
    'serialize_dining_table',
    'serialize_menu_item',
    'serialize_dining_order_item',
    'serialize_dining_order',
    'serialize_kitchen_station',
    'serialize_kot_item',
    'serialize_kot_ticket',
    'serialize_housekeeping_task',
    'serialize_lost_found',
    'serialize_maintenance_ticket',
    'serialize_transport_vehicle',
    'serialize_transport_driver',
    'serialize_transport_trip',
    'serialize_stock_item',
    'serialize_stock_movement',
    'serialize_purchase_order',
    'serialize_spa_service',
    'serialize_spa_appointment',
    'serialize_gate_log',
    'serialize_cloakroom_section',
    'serialize_cloakroom_slot',
    'serialize_cloakroom_ticket',
    'serialize_banquet_venue',
    'serialize_banquet_event',
    'serialize_ota_channel',
    'serialize_channel_mapping',
    'serialize_staff_attendance',
]
