"""Reusable operations query selectors re-exported across sub-domains."""
from .dining import (
    get_dining_tables_for_user,
    get_menu_items_for_user,
    get_dining_orders_for_user,
)
from .kitchen import (
    get_authorized_operational_events_since,
    get_kitchen_stations_for_user,
    get_kot_tickets_for_user,
    get_operational_events_since,
)
from .housekeeping import (
    get_housekeeping_tasks_for_user,
    get_lost_found_for_user,
)
from .maintenance import (
    get_maintenance_tickets_for_user,
)
from .transport import (
    get_transport_vehicles_for_user,
    get_transport_drivers_for_user,
    get_transport_trips_for_user,
)
from .security_cloakroom import (
    get_gate_logs_for_user,
    get_cloakroom_tickets_for_user,
    get_cloakroom_sections_for_user,
)
from .inventory import (
    get_stock_items_for_user,
    get_stock_movements_for_user,
    get_purchase_orders_for_user,
)
from .spa_banquets import (
    get_spa_services_for_user,
    get_spa_appointments_for_user,
    get_banquet_venues_for_user,
    get_banquet_events_for_user,
)
from .channels_hr import (
    get_ota_channels_for_user,
    get_channel_mappings_for_user,
    get_staff_attendance_for_user,
)

__all__ = [
    'get_dining_tables_for_user',
    'get_menu_items_for_user',
    'get_dining_orders_for_user',
    'get_authorized_operational_events_since',
    'get_kitchen_stations_for_user',
    'get_kot_tickets_for_user',
    'get_operational_events_since',
    'get_housekeeping_tasks_for_user',
    'get_lost_found_for_user',
    'get_maintenance_tickets_for_user',
    'get_transport_vehicles_for_user',
    'get_transport_drivers_for_user',
    'get_transport_trips_for_user',
    'get_gate_logs_for_user',
    'get_cloakroom_tickets_for_user',
    'get_cloakroom_sections_for_user',
    'get_stock_items_for_user',
    'get_stock_movements_for_user',
    'get_purchase_orders_for_user',
    'get_spa_services_for_user',
    'get_spa_appointments_for_user',
    'get_banquet_venues_for_user',
    'get_banquet_events_for_user',
    'get_ota_channels_for_user',
    'get_channel_mappings_for_user',
    'get_staff_attendance_for_user',
]
