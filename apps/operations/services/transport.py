"""Transport, Fleet, Driver, Vendor, and Trip Billing domain service."""
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from common.finance import assert_positive_money
from common.tenancy.access import get_authorized_property_ids
from apps.accounts.models import User
from apps.billing.services import DepartmentBillingService
from ..models import Driver, TransportTrip, TransportVehicle
from ..serializers import (
    serialize_transport_driver,
    serialize_transport_trip,
    serialize_transport_vehicle,
)
from .base import require_authorized_property
from .events import OperationalEventService


TRIP_STATUS_TRANSITIONS = {
    'requested': {'quoted', 'assigned', 'cancelled'},
    'quoted': {'assigned', 'cancelled'},
    'assigned': {'en_route_pickup', 'arrived_pickup', 'in_transit', 'completed', 'cancelled', 'no_show'},
    'en_route_pickup': {'arrived_pickup', 'in_transit', 'completed', 'cancelled', 'no_show'},
    'arrived_pickup': {'in_transit', 'completed', 'cancelled', 'no_show'},
    'in_transit': {'arrived_dropoff', 'completed', 'cancelled'},
    'arrived_dropoff': {'completed'},
    'completed': set(),
    'cancelled': set(),
    'no_show': set(),
}


class TransportService:
    """Service coordinating vehicles, drivers, vendors, trip dispatches, and folio billing."""

    VALID_VEHICLE_STATUSES = {c[0] for c in TransportVehicle.STATUS_CHOICES}
    VALID_DRIVER_STATUSES = {c[0] for c in Driver.STATUS_CHOICES}
    VALID_TRIP_STATUSES = {c[0] for c in TransportTrip.STATUS_CHOICES}

    @classmethod
    @transaction.atomic
    def create_vehicle(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        plate = (data.get("licensePlate") or "").strip()
        if not plate:
            raise ValidationError("licensePlate is required.")
        if TransportVehicle.objects.filter(organization=organization, license_plate=plate).exists():
            raise ValidationError(f"Vehicle with license plate '{plate}' already exists.")

        capacity = int(data.get("capacity", 4))
        if capacity < 1:
            raise ValidationError("Vehicle capacity must be at least 1.")

        v_status = str(data.get("status", "active")).lower()
        if v_status not in cls.VALID_VEHICLE_STATUSES:
            raise ValidationError(f"Unsupported vehicle status '{v_status}'.")

        vendor_user = None
        if data.get("vendorUserId"):
            try:
                vid = uuid.UUID(str(data["vendorUserId"]))
                vendor_user = User.objects.filter(organization=organization, id=vid, is_active=True).first()
            except (ValueError, TypeError):
                vendor_user = None
            if not vendor_user:
                raise ValidationError("Specified vendorUserId does not exist in this organization.")

        vehicle = TransportVehicle.objects.create(
            organization=organization,
            property=prop,
            vendor_user=vendor_user,
            vendor_name=data.get("vendorName", ""),
            name=data.get("name", f"Vehicle {plate}"),
            license_plate=plate,
            category=(data.get("category") or "sedan").lower(),
            capacity=capacity,
            status=v_status,
            make=data.get("make", ""),
            model=data.get("model", ""),
        )
        return vehicle

    @classmethod
    @transaction.atomic
    def update_vehicle(cls, vehicle, data):
        locked = TransportVehicle.objects.select_for_update().get(pk=vehicle.pk)
        if "status" in data:
            v_status = str(data["status"]).lower()
            if v_status not in cls.VALID_VEHICLE_STATUSES:
                raise ValidationError(f"Unsupported vehicle status '{v_status}'.")
            locked.status = v_status
        if "capacity" in data:
            cap = int(data["capacity"])
            if cap < 1:
                raise ValidationError("Vehicle capacity must be at least 1.")
            locked.capacity = cap
        if "vendorName" in data:
            locked.vendor_name = data["vendorName"]
        if "name" in data:
            locked.name = data["name"]
        locked.save()
        return locked

    @classmethod
    @transaction.atomic
    def create_driver(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        emp_id = data.get("employeeId") or data.get("userId")
        if not emp_id:
            raise ValidationError("employeeId is required.")
        try:
            emp_uuid = uuid.UUID(str(emp_id))
        except (ValueError, TypeError):
            raise ValidationError("Invalid employeeId UUID.")
        emp = User.objects.filter(organization=organization, id=emp_uuid, is_active=True).first()
        if not emp:
            raise ValidationError("Employee user not found in organization.")
        if prop is not None:
            allowed_ids = get_authorized_property_ids(emp, organization)
            if allowed_ids is not None and prop.id not in allowed_ids:
                raise PermissionDenied("Employee does not have access to this property.")
        if Driver.objects.filter(employee=emp).exists():
            raise ValidationError("A driver profile already exists for this employee.")

        lic_num = (data.get("licenseNumber") or "").strip()
        if not lic_num:
            raise ValidationError("licenseNumber is required.")
        if Driver.objects.filter(license_number=lic_num).exists():
            raise ValidationError(f"License number '{lic_num}' is already registered.")

        lic_expiry = data.get("licenseExpiry") or date(2030, 12, 31)
        if isinstance(lic_expiry, str):
            lic_expiry = date.fromisoformat(lic_expiry)

        d_status = str(data.get("status", "on_duty")).lower()
        if d_status not in cls.VALID_DRIVER_STATUSES:
            raise ValidationError(f"Unsupported driver status '{d_status}'.")

        assigned_vehicle = None
        if data.get("assignedVehicleId"):
            try:
                vid = uuid.UUID(str(data["assignedVehicleId"]))
                assigned_vehicle = TransportVehicle.objects.filter(organization=organization, id=vid).first()
            except (ValueError, TypeError):
                assigned_vehicle = None
            if not assigned_vehicle:
                raise ValidationError("Assigned vehicle not found in organization.")
            if prop and assigned_vehicle.property_id and assigned_vehicle.property_id != prop.id:
                raise PermissionDenied("Assigned vehicle belongs to a different property.")

        vendor_user = None
        if data.get("vendorUserId"):
            try:
                vendor_user = User.objects.filter(
                    organization=organization, id=uuid.UUID(str(data["vendorUserId"])), is_active=True
                ).first()
            except (ValueError, TypeError):
                vendor_user = None

        driver = Driver.objects.create(
            organization=organization,
            property=prop,
            vendor_user=vendor_user,
            vendor_name=data.get("vendorName", ""),
            employee=emp,
            license_number=lic_num,
            license_type=data.get("licenseType", "B"),
            license_expiry=lic_expiry,
            status=d_status,
            phone=data.get("phone", ""),
            assigned_vehicle=assigned_vehicle,
        )
        return driver

    @classmethod
    @transaction.atomic
    def create_trip(cls, organization, user, data, request=None):
        prop = require_authorized_property(organization, user, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for organization.")

        post_to_folio = bool(data.get("postToFolio"))
        raw_amount = data.get("amount") if "amount" in data else data.get("fare")
        charge_amount = None
        if raw_amount is not None and raw_amount != '':
            try:
                charge_amount = Decimal(str(raw_amount))
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError("Invalid fare/amount format.")
            if charge_amount < Decimal("0.00"):
                raise ValidationError("Trip fare/amount cannot be negative.")

        folio = None
        if post_to_folio:
            if not charge_amount or charge_amount <= Decimal("0.00"):
                raise ValidationError("Transport amount must be greater than zero when posting to folio.")
            charge_amount = assert_positive_money(charge_amount, field_name="amount")
            folio = DepartmentBillingService.resolve_open_folio(
                user,
                room_number=data.get("roomNumber"),
                folio_id=data.get("folioId"),
                property_obj=prop,
            )
            if not folio:
                return None, None

        trip = TransportTrip.objects.create(
            organization=organization,
            property=prop,
            trip_number=f"TRP-{uuid.uuid4().hex[:6].upper()}",
            guest_name=data.get("guestName", "Guest"),
            room_number=data.get("roomNumber", ""),
            pickup_location=data.get("pickupLocation", prop.name),
            dropoff_location=data.get("dropoffLocation", "Airport"),
            pickup_time=data.get("pickupTime") or timezone.now(),
            passenger_count=int(data.get("passengerCount", 1)),
            flight_number=data.get("flightNumber", ""),
            vendor_name=data.get("vendorName", ""),
            fare=charge_amount,
            status=data.get("status", "requested"),
        )
        event = None
        if post_to_folio and folio is not None:
            event = DepartmentBillingService.post_department_charge(
                folio=folio,
                department='transport',
                description=f"Transport {trip.trip_number}: {trip.pickup_location} -> {trip.dropoff_location}",
                amount=charge_amount,
                posted_by=user,
                idempotency_key=data.get("idempotencyKey") or f"transport-trip-{trip.id}",
            )
            trip.billed_charge_event = event
            trip.billed_at = timezone.now()
            trip.payment_method = 'ROOM_FOLIO'
            trip.save(update_fields=['billed_charge_event', 'billed_at', 'payment_method', 'updated_at'])

        OperationalEventService.emit(
            organization=organization,
            channel='transport',
            event_type='TRANSPORT_TRIP_CREATED',
            entity_type='TransportTrip',
            entity_id=trip.id,
            payload=serialize_transport_trip(trip),
            property_obj=prop,
        )
        return trip, event

    @classmethod
    @transaction.atomic
    def dispatch_trip(cls, trip, data, actor=None):
        locked = TransportTrip.objects.select_for_update().select_related('property', 'vehicle', 'driver__employee').get(pk=trip.pk)
        if locked.status in ('completed', 'cancelled', 'no_show'):
            raise ValidationError(f"Cannot dispatch a trip with status '{locked.status}'.")

        v_id = data.get("vehicleId")
        d_id = data.get("driverId")

        if v_id:
            try:
                v_uuid = uuid.UUID(str(v_id))
                vehicle = TransportVehicle.objects.select_for_update().filter(
                    organization=locked.organization, id=v_uuid
                ).first()
            except (ValueError, TypeError):
                vehicle = None
            if not vehicle:
                raise ValidationError("Selected vehicle not found in this organization.")
            if vehicle.property_id and vehicle.property_id != locked.property_id:
                raise PermissionDenied("Vehicle belongs to a different property than this trip.")
            if vehicle.status != 'active':
                raise ValidationError(f"Vehicle '{vehicle.name}' is unavailable (status: {vehicle.status}).")
            locked.vehicle = vehicle
            if vehicle.vendor_name and not locked.vendor_name:
                locked.vendor_name = vehicle.vendor_name

        if d_id:
            try:
                d_uuid = uuid.UUID(str(d_id))
                driver = Driver.objects.select_for_update().select_related('employee').filter(
                    organization=locked.organization, id=d_uuid
                ).first()
            except (ValueError, TypeError):
                driver = None
            if not driver:
                raise ValidationError("Selected driver not found in this organization.")
            if driver.property_id and driver.property_id != locked.property_id:
                raise PermissionDenied("Driver belongs to a different property than this trip.")
            if driver.status in ('unavailable', 'terminated'):
                raise ValidationError(f"Driver is unavailable (status: {driver.status}).")
            locked.driver = driver
            if driver.vendor_name and not locked.vendor_name:
                locked.vendor_name = driver.vendor_name

        if locked.status in ('requested', 'quoted'):
            locked.status = 'assigned'
        locked.save()

        emit_audit_event(
            action='TRANSPORT_TRIP_DISPATCHED',
            resource_type='TransportTrip',
            resource_id=locked.id,
            actor=actor,
            organization=locked.organization,
            metadata={
                'trip_number': locked.trip_number,
                'vehicle_id': str(locked.vehicle_id) if locked.vehicle_id else None,
                'driver_id': str(locked.driver_id) if locked.driver_id else None,
            },
        )
        OperationalEventService.emit(
            organization=locked.organization,
            channel='transport',
            event_type='TRANSPORT_TRIP_DISPATCHED',
            entity_type='TransportTrip',
            entity_id=locked.id,
            payload=serialize_transport_trip(locked),
            property_obj=locked.property,
        )
        return locked

    @classmethod
    @transaction.atomic
    def transition_trip_status(cls, trip, new_status=None, data=None, actor=None):
        data = data or {}
        locked = TransportTrip.objects.select_for_update().select_related('property', 'vehicle', 'driver__employee').get(pk=trip.pk)

        if new_status:
            target = str(new_status).lower()
            if target not in cls.VALID_TRIP_STATUSES:
                raise ValidationError(f"Unsupported transport trip status '{new_status}'.")
            if target != locked.status:
                allowed = TRIP_STATUS_TRANSITIONS.get(locked.status, set())
                if target not in allowed:
                    raise ValidationError(
                        f"Invalid trip status transition from '{locked.status}' to '{target}'."
                    )
                locked.status = target
                now = timezone.now()
                if target in ('arrived_pickup', 'in_transit') and not locked.actual_pickup_time:
                    locked.actual_pickup_time = now
                elif target in ('arrived_dropoff', 'completed') and not locked.actual_dropoff_time:
                    locked.actual_dropoff_time = now

        if "fare" in data and data["fare"] is not None:
            try:
                dec_fare = Decimal(str(data["fare"]))
                if dec_fare < Decimal("0.00"):
                    raise ValidationError("Fare cannot be negative.")
                locked.fare = dec_fare
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError("Invalid fare format.")

        if "notes" in data:
            locked.notes = data["notes"]

        locked.save()
        OperationalEventService.emit(
            organization=locked.organization,
            channel='transport',
            event_type='TRANSPORT_TRIP_UPDATED',
            entity_type='TransportTrip',
            entity_id=locked.id,
            payload=serialize_transport_trip(locked),
            property_obj=locked.property,
        )
        return locked

    @classmethod
    @transaction.atomic
    def post_trip_to_folio(cls, trip, user, data):
        locked = TransportTrip.objects.select_for_update().select_related('property', 'billed_charge_event').get(pk=trip.pk)
        idempotency_key = data.get("idempotencyKey") or data.get("idempotency_key")

        if locked.billed_charge_event_id is not None:
            if idempotency_key and locked.billed_charge_event.idempotency_key == idempotency_key:
                return {
                    "success": True,
                    "idempotent": True,
                    "tripId": str(locked.id),
                    "folioId": str(locked.billed_charge_event.folio_id),
                    "eventId": locked.billed_charge_event.event_id,
                    "totalCharged": float(locked.billed_charge_event.total_amount),
                }
            raise ValidationError(f"Transport trip {locked.trip_number} has already been billed to a folio.")

        if locked.status in ('cancelled', 'no_show'):
            raise ValidationError(f"Cannot bill a '{locked.status}' transport trip.")

        raw_amount = data.get("amount") if "amount" in data else locked.fare
        if raw_amount is None:
            raise ValidationError("Transport fare/amount is required for folio billing.")
        try:
            dec_amount = assert_positive_money(Decimal(str(raw_amount)), field_name="amount")
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationError("Invalid amount format.")

        folio = DepartmentBillingService.resolve_open_folio(
            user,
            room_number=data.get("roomNumber") or locked.room_number,
            folio_id=data.get("folioId"),
            property_obj=locked.property,
        )
        if not folio:
            return None
        if folio.property_id != locked.property_id:
            raise PermissionDenied("Guest folio belongs to a different property than this transport trip.")

        event = DepartmentBillingService.post_department_charge(
            folio=folio,
            department='transport',
            description=f"Transport {locked.trip_number}: {locked.pickup_location} -> {locked.dropoff_location}",
            amount=dec_amount,
            posted_by=user,
            idempotency_key=idempotency_key or f"transport-trip-{locked.id}",
        )
        locked.billed_charge_event = event
        locked.billed_at = timezone.now()
        locked.fare = dec_amount
        locked.payment_method = 'ROOM_FOLIO'
        if data.get("roomNumber"):
            locked.room_number = data["roomNumber"]
        locked.save(update_fields=['billed_charge_event', 'billed_at', 'fare', 'payment_method', 'room_number', 'updated_at'])

        return {
            "success": True,
            "tripId": str(locked.id),
            "folioId": str(folio.id),
            "eventId": event.event_id,
            "totalCharged": float(event.total_amount),
        }
