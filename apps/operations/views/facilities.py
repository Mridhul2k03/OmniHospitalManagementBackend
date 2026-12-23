"""Backward-compatible re-exports for all extracted operations sub-domain views."""
from .security_cloakroom import (  # noqa: F401
    SecurityGateLogsView,
    SecurityGateExitView,
    CloakroomSectionsView,
    CloakroomSectionDetailView,
    CloakroomSlotsView,
    CloakroomSlotDetailView,
    CloakroomTicketsView,
    CloakroomReleaseView,
)
from .inventory import (  # noqa: F401
    InventoryStockView,
    InventoryStockConsumeView,
    InventoryMovementsView,
    InventoryPurchaseOrderView,
    InventoryPurchaseOrderReceiveView,
)
from .spa_banquets import (  # noqa: F401
    SpaServicesView,
    SpaAppointmentsView,
    SpaAppointmentFolioView,
    EventsVenuesView,
    EventsVenueAvailabilityView,
    EventsView,
    EventsFolioView,
)
from .channels_hr import (  # noqa: F401
    ChannelsListView,
    ChannelsSyncView,
    ChannelMappingsView,
    HRStaffView,
    HRAttendanceReportView,
)

__all__ = [
    'SecurityGateLogsView',
    'SecurityGateExitView',
    'CloakroomSectionsView',
    'CloakroomSectionDetailView',
    'CloakroomSlotsView',
    'CloakroomSlotDetailView',
    'CloakroomTicketsView',
    'CloakroomReleaseView',
    'InventoryStockView',
    'InventoryStockConsumeView',
    'InventoryMovementsView',
    'InventoryPurchaseOrderView',
    'InventoryPurchaseOrderReceiveView',
    'SpaServicesView',
    'SpaAppointmentsView',
    'SpaAppointmentFolioView',
    'EventsVenuesView',
    'EventsVenueAvailabilityView',
    'EventsView',
    'EventsFolioView',
    'ChannelsListView',
    'ChannelsSyncView',
    'ChannelMappingsView',
    'HRStaffView',
    'HRAttendanceReportView',
]
