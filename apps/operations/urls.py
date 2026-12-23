from django.urls import path
from .views import (
    DiningTablesView,
    MenuItemsView,
    DiningOrdersView,
    DiningOrderStatusView,
    DiningOrderBillingView,
    DiningOrderKOTView,
    DiningOrderFolioView,
    PostOrderToRoomView,
    KitchenStationsView,
    KitchenDisplaySummaryView,
    KOTOrdersView,
    KOTOrderItemStatusView,
    CancelKOTOrderView,
    KOTEventsReplayView,
    HousekeepingTasksView,
    HousekeepingTaskAssignView,
    HousekeepingChecklistView,
    LostAndFoundView,
    LostAndFoundClaimView,
    MaintenanceTicketsView,
    AssignTechnicianView,
    TransportTripsView,
    DispatchTripView,
    TransportTripFolioView,
    TransportVehiclesView,
    TransportDriversView,
    SpaServicesView,
    SpaAppointmentsView,
    SpaAppointmentFolioView,
    SecurityGateLogsView,
    SecurityGateExitView,
    InventoryStockView,
    InventoryStockConsumeView,
    InventoryMovementsView,
    InventoryPurchaseOrderView,
    InventoryPurchaseOrderReceiveView,
    EventsVenuesView,
    EventsVenueAvailabilityView,
    EventsView,
    EventsFolioView,
    OperationalEventsReplayView,
    OperationalEventAckView,
    CloakroomSectionsView,
    CloakroomSectionDetailView,
    CloakroomSlotsView,
    CloakroomSlotDetailView,
    CloakroomTicketsView,
    CloakroomReleaseView,
    ChannelsListView,
    ChannelsSyncView,
    ChannelMappingsView,
    HRStaffView,
    HRAttendanceReportView,
)

dining_urlpatterns = [
    path('tables/', DiningTablesView.as_view(), name='dining-tables'),
    path('tables/<str:pk>/', DiningTablesView.as_view(), name='dining-table-detail'),
    path('menu/', MenuItemsView.as_view(), name='dining-menu'),
    path('menu/<str:pk>/', MenuItemsView.as_view(), name='dining-menu-detail'),
    path('menu-items/', MenuItemsView.as_view(), name='dining-menu-items'),
    path('menu-items/<str:pk>/', MenuItemsView.as_view(), name='dining-menu-item-detail'),
    path('orders/', DiningOrdersView.as_view(), name='dining-orders'),
    path('orders/kot/', DiningOrderKOTView.as_view(), name='dining-orders-kot'),
    path('orders/folio/', DiningOrderFolioView.as_view(), name='dining-orders-folio'),
    path('orders/<str:order_id>/post-to-room/', PostOrderToRoomView.as_view(), name='dining-post-to-room'),
    path('orders/<str:pk>/', DiningOrdersView.as_view(), name='dining-order-detail'),
    path('orders/<str:pk>/status/', DiningOrderStatusView.as_view(), name='dining-order-status'),
    path('orders/<str:pk>/bill/', DiningOrderBillingView.as_view(), name='dining-order-bill'),
    path('kot/', KOTOrdersView.as_view(), name='dining-kot'),
    path('kot/<str:pk>/', KOTOrdersView.as_view(), name='dining-kot-detail'),
    path('kot/<str:pk>/status/', KOTOrdersView.as_view(), name='dining-kot-status'),
    path('kot/<str:pk>/items/<str:item_id>/status/', KOTOrderItemStatusView.as_view(), name='dining-kot-item-status'),
    path('kot/<str:pk>/cancel/', CancelKOTOrderView.as_view(), name='dining-kot-cancel'),
]

kot_urlpatterns = [
    path('stations/', KitchenStationsView.as_view(), name='kot-stations'),
    path('kds/', KitchenDisplaySummaryView.as_view(), name='kot-kds-board'),
    path('orders/', KOTOrdersView.as_view(), name='kot-orders-list'),
    path('orders/<str:pk>/', KOTOrdersView.as_view(), name='kot-orders-detail'),
    path('orders/<str:pk>/status/', KOTOrdersView.as_view(), name='kot-orders-status'),
    path('orders/<str:pk>/items/<str:item_id>/status/', KOTOrderItemStatusView.as_view(), name='kot-orders-item-status'),
    path('orders/<str:pk>/cancel/', CancelKOTOrderView.as_view(), name='kot-orders-cancel'),
    path('events/', KOTEventsReplayView.as_view(), name='kot-events-replay'),
]

housekeeping_urlpatterns = [
    path('tasks/', HousekeepingTasksView.as_view(), name='housekeeping-tasks'),
    path('tasks/<str:pk>/', HousekeepingTasksView.as_view(), name='housekeeping-task-detail'),
    path('tasks/<str:pk>/assign/', HousekeepingTaskAssignView.as_view(), name='housekeeping-task-assign'),
    path('tasks/<str:pk>/checklist/', HousekeepingChecklistView.as_view(), name='housekeeping-task-checklist'),
    path('lost-found/', LostAndFoundView.as_view(), name='housekeeping-lost-found'),
    path('lost-found/<str:pk>/claim/', LostAndFoundClaimView.as_view(), name='housekeeping-lost-found-claim'),
]

maintenance_urlpatterns = [
    path('tickets/', MaintenanceTicketsView.as_view(), name='maintenance-tickets'),
    path('tickets/<str:pk>/', MaintenanceTicketsView.as_view(), name='maintenance-ticket-detail'),
    path('tickets/<str:pk>/assign/', AssignTechnicianView.as_view(), name='maintenance-ticket-assign'),
    path('work-orders/', MaintenanceTicketsView.as_view(), name='maintenance-work-orders'),
    path('work-orders/<str:pk>/', MaintenanceTicketsView.as_view(), name='maintenance-work-orders-detail'),
    path('work-orders/<str:pk>/assign/', AssignTechnicianView.as_view(), name='maintenance-work-orders-assign'),
]

transport_urlpatterns = [
    path('trips/', TransportTripsView.as_view(), name='transport-trips'),
    path('trips/<str:pk>/', TransportTripsView.as_view(), name='transport-trip-detail'),
    path('trips/<str:pk>/dispatch/', DispatchTripView.as_view(), name='transport-trip-dispatch'),
    path('trips/<str:pk>/folio/', TransportTripFolioView.as_view(), name='transport-trip-folio'),
    path('vehicles/', TransportVehiclesView.as_view(), name='transport-vehicles'),
    path('vehicles/<str:pk>/', TransportVehiclesView.as_view(), name='transport-vehicle-detail'),
    path('fleet/', TransportVehiclesView.as_view(), name='transport-fleet'),
    path('drivers/', TransportDriversView.as_view(), name='transport-drivers'),
    path('drivers/<str:pk>/', TransportDriversView.as_view(), name='transport-driver-detail'),
]

spa_urlpatterns = [
    path('services/', SpaServicesView.as_view(), name='spa-services'),
    path('services/<str:pk>/', SpaServicesView.as_view(), name='spa-service-detail'),
    path('appointments/', SpaAppointmentsView.as_view(), name='spa-appointments'),
    path('appointments/<str:pk>/', SpaAppointmentsView.as_view(), name='spa-appointment-detail'),
    path('appointments/<str:pk>/folio/', SpaAppointmentFolioView.as_view(), name='spa-appointment-folio'),
]

security_urlpatterns = [
    path('gate-logs/', SecurityGateLogsView.as_view(), name='security-gate-logs'),
    path('gate-logs/<str:pk>/', SecurityGateLogsView.as_view(), name='security-gate-log-detail'),
    path('gate-logs/<str:pk>/exit/', SecurityGateExitView.as_view(), name='security-gate-exit'),
    path('cloakroom/', CloakroomTicketsView.as_view(), name='security-cloakroom'),
    path('cloakroom/<str:pk>/release/', CloakroomReleaseView.as_view(), name='security-cloakroom-release'),
]

inventory_urlpatterns = [
    path('stock/', InventoryStockView.as_view(), name='inventory-stock'),
    path('stock/<str:pk>/', InventoryStockView.as_view(), name='inventory-stock-detail'),
    path('stock/<str:pk>/consume/', InventoryStockConsumeView.as_view(), name='inventory-stock-consume'),
    path('movements/', InventoryMovementsView.as_view(), name='inventory-movements'),
    path('po/', InventoryPurchaseOrderView.as_view(), name='inventory-po'),
    path('po/<str:pk>/', InventoryPurchaseOrderView.as_view(), name='inventory-po-detail'),
    path('po/<str:pk>/receive/', InventoryPurchaseOrderReceiveView.as_view(), name='inventory-po-receive'),
]

events_urlpatterns = [
    path('', EventsView.as_view(), name='events-list'),
    path('replay/', OperationalEventsReplayView.as_view(), name='events-replay'),
    path('ack/', OperationalEventAckView.as_view(), name='events-ack'),
    path('venues/', EventsVenuesView.as_view(), name='events-venues'),
    path('venues/<str:pk>/', EventsVenuesView.as_view(), name='events-venue-detail'),
    path('venues/<str:pk>/availability/', EventsVenueAvailabilityView.as_view(), name='events-venue-availability'),
    path('<str:pk>/', EventsView.as_view(), name='events-detail'),
    path('<str:pk>/folio/', EventsFolioView.as_view(), name='events-folio'),
]

cloakroom_urlpatterns = [
    path('sections/', CloakroomSectionsView.as_view(), name='cloakroom-sections'),
    path('sections/<str:pk>/', CloakroomSectionDetailView.as_view(), name='cloakroom-section-detail'),
    path('slots/', CloakroomSlotsView.as_view(), name='cloakroom-slots'),
    path('slots/<str:pk>/', CloakroomSlotDetailView.as_view(), name='cloakroom-slot-detail'),
    path('tickets/', CloakroomTicketsView.as_view(), name='cloakroom-tickets'),
    path('tickets/<str:pk>/', CloakroomTicketsView.as_view(), name='cloakroom-ticket-detail'),
    path('tickets/<str:pk>/release/', CloakroomReleaseView.as_view(), name='cloakroom-release'),
]

channels_urlpatterns = [
    path('', ChannelsListView.as_view(), name='channels-list'),
    path('sync/', ChannelsSyncView.as_view(), name='channels-sync'),
    path('<str:pk>/', ChannelsListView.as_view(), name='channels-detail'),
    path('<str:pk>/mappings/', ChannelMappingsView.as_view(), name='channels-mappings'),
]

hr_urlpatterns = [
    path('staff/', HRStaffView.as_view(), name='hr-staff'),
    path('staff/<str:pk>/', HRStaffView.as_view(), name='hr-staff-detail'),
    path('reports/', HRAttendanceReportView.as_view(), name='hr-reports'),
]
