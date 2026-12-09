"""Transport, Fleet, Driver, and Trip query selectors."""
from django.db.models import Q
from ..models import TransportVehicle, Driver, TransportTrip


def get_transport_vehicles_for_user(user, property_id=None, status_filter=None):
    qs = TransportVehicle.objects.for_user(user).select_related('property', 'vendor_user')
    if getattr(user, 'role', '') == 'TRANSPORT_VENDOR':
        qs = qs.filter(vendor_user=user)
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    return qs


def get_transport_drivers_for_user(user, property_id=None, status_filter=None):
    qs = Driver.objects.for_user(user).select_related('property', 'employee', 'assigned_vehicle', 'vendor_user')
    if getattr(user, 'role', '') == 'TRANSPORT_VENDOR':
        qs = qs.filter(vendor_user=user)
    elif getattr(user, 'role', '') == 'DRIVER':
        qs = qs.filter(employee=user)
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    return qs


def get_transport_trips_for_user(user, property_id=None, status_filter=None):
    qs = TransportTrip.objects.for_user(user).select_related(
        'property', 'vehicle', 'driver__employee', 'billed_charge_event'
    )
    role = getattr(user, 'role', '')
    if role == 'DRIVER':
        qs = qs.filter(driver__employee=user)
    elif role == 'TRANSPORT_VENDOR':
        qs = qs.filter(Q(vehicle__vendor_user=user) | Q(driver__vendor_user=user))
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    return qs
