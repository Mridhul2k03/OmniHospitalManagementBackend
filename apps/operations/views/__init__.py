"""Operations views package re-exporting all sub-domain API views."""
from .dining import (
    DiningTablesView,
    MenuItemsView,
    DiningOrdersView,
    DiningOrderStatusView,
    DiningOrderBillingView,
    DiningOrderKOTView,
    DiningOrderFolioView,
    PostOrderToRoomView,
)
from .kitchen import (
    KitchenStationsView,
    KitchenDisplaySummaryView,
    KOTOrdersView,
    KOTOrderItemStatusView,
    CancelKOTOrderView,
    KOTEventsReplayView,
)
from .housekeeping import (
    HousekeepingTasksView,
    HousekeepingTaskAssignView,
    HousekeepingChecklistView,
    LostAndFoundView,
    LostAndFoundClaimView,
)
from .maintenance import (
    MaintenanceTicketsView,
    AssignTechnicianView,
)
from .transport import (
    TransportTripsView,
    DispatchTripView,
    TransportTripFolioView,
    TransportVehiclesView,
    TransportDriversView,
)
from .security_cloakroom import (
    SecurityGateLogsView,
    SecurityGateExitView,
    CloakroomTicketsView,
    CloakroomReleaseView,
)
from .inventory import (
    InventoryStockView,
    InventoryStockConsumeView,
    InventoryMovementsView,
    InventoryPurchaseOrderView,
    InventoryPurchaseOrderReceiveView,
)
from .spa_banquets import (
    SpaServicesView,
    SpaAppointmentsView,
    SpaAppointmentFolioView,
    EventsVenuesView,
    EventsVenueAvailabilityView,
    EventsView,
    EventsFolioView,
)
from .events import (
    OperationalEventsReplayView,
    OperationalEventAckView,
)
from .channels_hr import (
    ChannelsListView,
    ChannelsSyncView,
    ChannelMappingsView,
    HRStaffView,
    HRAttendanceReportView,
)

__all__ = [
    'DiningTablesView',
    'MenuItemsView',
    'DiningOrdersView',
    'DiningOrderStatusView',
    'DiningOrderBillingView',
    'DiningOrderKOTView',
    'DiningOrderFolioView',
    'PostOrderToRoomView',
    'KitchenStationsView',
    'KitchenDisplaySummaryView',
    'KOTOrdersView',
    'KOTOrderItemStatusView',
    'CancelKOTOrderView',
    'KOTEventsReplayView',
    'HousekeepingTasksView',
    'HousekeepingTaskAssignView',
    'HousekeepingChecklistView',
    'LostAndFoundView',
    'LostAndFoundClaimView',
    'MaintenanceTicketsView',
    'AssignTechnicianView',
    'TransportTripsView',
    'DispatchTripView',
    'TransportTripFolioView',
    'TransportVehiclesView',
    'TransportDriversView',
    'SpaServicesView',
    'SpaAppointmentsView',
    'SpaAppointmentFolioView',
    'SecurityGateLogsView',
    'SecurityGateExitView',
    'InventoryStockView',
    'InventoryStockConsumeView',
    'InventoryMovementsView',
    'InventoryPurchaseOrderView',
    'InventoryPurchaseOrderReceiveView',
    'EventsVenuesView',
    'EventsVenueAvailabilityView',
    'EventsView',
    'EventsFolioView',
    'CloakroomTicketsView',
    'CloakroomReleaseView',
    'OperationalEventsReplayView',
    'OperationalEventAckView',
    'ChannelsListView',
    'ChannelsSyncView',
    'ChannelMappingsView',
    'HRStaffView',
    'HRAttendanceReportView',
]
