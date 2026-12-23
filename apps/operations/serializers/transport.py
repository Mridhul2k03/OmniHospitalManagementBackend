"""Transport, Fleet, Driver, Vendor, and Trip serializers."""
from ..models import TransportVehicle, Driver, TransportTrip


def _can_view_guest_pii(viewer) -> bool:
    if viewer is None:
        return True
    role = getattr(viewer, 'role', '')
    return role != 'SHAREHOLDER' or bool(getattr(viewer, 'is_superuser', False))


def _mask_name(value: str) -> str:
    if not value:
        return ''
    parts = value.strip().split()
    return ' '.join(f"{p[0]}***" for p in parts if p)


def _mask_phone(value: str) -> str:
    if not value:
        return ''
    digits = value.strip()
    return f"***{digits[-4:]}" if len(digits) >= 4 else "***"


def serialize_transport_vehicle(vehicle: TransportVehicle) -> dict:
    return {
        "id": str(vehicle.id),
        "propertyId": str(vehicle.property_id) if vehicle.property_id else None,
        "name": vehicle.name,
        "licensePlate": vehicle.license_plate,
        "category": vehicle.category,
        "capacity": vehicle.capacity,
        "status": vehicle.status,
        "make": vehicle.make,
        "model": vehicle.model,
        "vendorName": vehicle.vendor_name,
        "vendorUserId": str(vehicle.vendor_user_id) if vehicle.vendor_user_id else None,
    }


def serialize_transport_driver(driver: Driver, viewer=None) -> dict:
    can_pii = _can_view_guest_pii(viewer)
    return {
        "id": str(driver.id),
        "propertyId": str(driver.property_id) if driver.property_id else None,
        "name": driver.employee.full_name if driver.employee else "",
        "phone": driver.phone if can_pii else _mask_phone(driver.phone),
        "licenseType": driver.license_type,
        "licenseExpiry": driver.license_expiry.isoformat() if driver.license_expiry else None,
        "status": driver.status,
        "assignedVehicleId": str(driver.assigned_vehicle_id) if driver.assigned_vehicle_id else None,
        "assignedVehicle": driver.assigned_vehicle.name if driver.assigned_vehicle else "",
        "vendorName": driver.vendor_name,
        "vendorUserId": str(driver.vendor_user_id) if driver.vendor_user_id else None,
    }


def _fmt_dt(val):
    if not val:
        return None
    return val.isoformat() if hasattr(val, 'isoformat') else str(val)


def serialize_transport_trip(trip: TransportTrip, viewer=None) -> dict:
    can_pii = _can_view_guest_pii(viewer)
    return {
        "id": str(trip.id),
        "tripNumber": trip.trip_number,
        "propertyId": str(trip.property_id),
        "guestName": trip.guest_name if can_pii else _mask_name(trip.guest_name),
        "roomNumber": trip.room_number,
        "pickupLocation": trip.pickup_location,
        "dropoffLocation": trip.dropoff_location,
        "pickupTime": _fmt_dt(trip.pickup_time),
        "passengerCount": trip.passenger_count,
        "flightNumber": trip.flight_number,
        "status": trip.status,
        "fare": float(trip.fare) if trip.fare is not None else None,
        "paymentMethod": trip.payment_method,
        "billedChargeEventId": str(trip.billed_charge_event_id) if trip.billed_charge_event_id else None,
        "billedAt": _fmt_dt(trip.billed_at),
        "vendorName": trip.vendor_name,
        "vehicleId": str(trip.vehicle_id) if trip.vehicle_id else None,
        "vehicleName": trip.vehicle.name if trip.vehicle else "Unassigned",
        "vehiclePlate": trip.vehicle.license_plate if trip.vehicle else "",
        "vehicleTypeRequested": getattr(trip, 'vehicle_type_requested', ''),
        "driverId": str(trip.driver_id) if trip.driver_id else None,
        "driverName": trip.driver.employee.full_name if trip.driver and trip.driver.employee else "Unassigned",
        "actualPickupTime": _fmt_dt(trip.actual_pickup_time),
        "actualDropoffTime": _fmt_dt(trip.actual_dropoff_time),
    }
