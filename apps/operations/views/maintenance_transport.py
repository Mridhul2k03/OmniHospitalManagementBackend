"""Backward-compatible re-exports for Maintenance and Transport views."""
from .maintenance import MaintenanceTicketsView, AssignTechnicianView
from .transport import (
    TransportTripsView,
    DispatchTripView,
    TransportTripFolioView,
    TransportVehiclesView,
    TransportDriversView,
)

__all__ = [
    'MaintenanceTicketsView',
    'AssignTechnicianView',
    'TransportTripsView',
    'DispatchTripView',
    'TransportTripFolioView',
    'TransportVehiclesView',
    'TransportDriversView',
]
