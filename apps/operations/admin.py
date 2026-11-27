from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import (
    DiningSection, DiningTable, MenuCategory, MenuItem, DiningOrder, DiningOrderItem,
    KitchenStation, KOTTicket, KOTItem,
    HousekeepingTaskType, HousekeepingTask, LostAndFoundItem,
    MaintenanceCategory, MaintenanceTicket, MaintenanceLog,
    TransportVehicle, Driver, TransportTrip,
    StockCategory, StockItem, StockMovement, PurchaseOrder, PurchaseOrderItem,
    SpaService, SpaAppointment, SecurityGateLog, CloakroomTicket,
    BanquetVenue, BanquetEvent, OTAChannel, ChannelMapping, StaffAttendance,
    OperationalEvent,
)

for model in [
    DiningSection, DiningTable, MenuCategory, MenuItem, DiningOrder, DiningOrderItem,
    KitchenStation, KOTTicket, KOTItem,
    HousekeepingTaskType, HousekeepingTask, LostAndFoundItem,
    MaintenanceCategory, MaintenanceTicket, MaintenanceLog,
    TransportVehicle, Driver, TransportTrip,
    StockCategory, StockItem, StockMovement, PurchaseOrder, PurchaseOrderItem,
    SpaService, SpaAppointment, SecurityGateLog, CloakroomTicket,
    BanquetVenue, BanquetEvent, OTAChannel, ChannelMapping, StaffAttendance,
    OperationalEvent,
]:
    @admin.register(model)
    class _UnfoldOpsAdmin(ModelAdmin):
        pass
