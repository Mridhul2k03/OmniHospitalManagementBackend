"""
Persistent Operations Models split cleanly by internal sub-domain.
Preserves app_label='operations', table names, and model identities.
"""
from .dining import (
    DiningSection,
    DiningTable,
    MenuCategory,
    MenuItem,
    DiningOrder,
    DiningOrderItem,
)
from .kitchen import (
    KitchenStation,
    KOTTicket,
    KOTItem,
)
from .housekeeping import (
    HousekeepingTaskType,
    HousekeepingTask,
    LostAndFoundItem,
)
from .maintenance import (
    MaintenanceCategory,
    MaintenanceTicket,
    MaintenanceLog,
)
from .transport import (
    TransportVehicle,
    Driver,
    TransportTrip,
)
from .inventory import (
    StockCategory,
    StockItem,
    StockMovement,
    PurchaseOrder,
    PurchaseOrderItem,
)
from .spa import (
    SpaService,
    SpaAppointment,
)
from .security import (
    SecurityGateLog,
    CloakroomSection,
    CloakroomSlot,
    CloakroomTicket,
)
from .banquets import (
    BanquetVenue,
    BanquetEvent,
)
from .channels import (
    OTAChannel,
    ChannelMapping,
)
from .hr import StaffAttendance
from .events import OperationalEvent

__all__ = [
    'DiningSection',
    'DiningTable',
    'MenuCategory',
    'MenuItem',
    'DiningOrder',
    'DiningOrderItem',
    'KitchenStation',
    'KOTTicket',
    'KOTItem',
    'HousekeepingTaskType',
    'HousekeepingTask',
    'LostAndFoundItem',
    'MaintenanceCategory',
    'MaintenanceTicket',
    'MaintenanceLog',
    'TransportVehicle',
    'Driver',
    'TransportTrip',
    'StockCategory',
    'StockItem',
    'StockMovement',
    'PurchaseOrder',
    'PurchaseOrderItem',
    'SpaService',
    'SpaAppointment',
    'SecurityGateLog',
    'CloakroomSection',
    'CloakroomSlot',
    'CloakroomTicket',
    'BanquetVenue',
    'BanquetEvent',
    'OTAChannel',
    'ChannelMapping',
    'StaffAttendance',
    'OperationalEvent',
]
