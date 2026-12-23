"""Transport and fleet dispatch models."""
from django.db import models
from django.core.validators import MinValueValidator
from common.tenancy.models import TenantScopedModel
from apps.properties.models import Property
from apps.accounts.models import User
from apps.guests.models import GuestProfile


class TransportVehicle(TenantScopedModel):
    """Transport vehicles"""
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('maintenance', 'Under Maintenance'),
        ('out_of_service', 'Out of Service'),
        ('retired', 'Retired'),
    ]

    CATEGORY_CHOICES = [
        ('sedan', 'Sedan'),
        ('suv', 'SUV'),
        ('van', 'Van / Minibus'),
        ('bus', 'Bus'),
        ('limousine', 'Limousine'),
        ('golf_cart', 'Golf Cart / Buggy'),
        ('other', 'Other'),
    ]

    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, null=True, blank=True, related_name='transport_vehicles'
    )
    vendor_user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='vendor_vehicles', limit_choices_to={'role': 'TRANSPORT_VENDOR'}
    )
    vendor_name = models.CharField(max_length=200, blank=True, default='')
    name = models.CharField(max_length=200)
    license_plate = models.CharField(max_length=32, unique=True, db_index=True)
    category = models.CharField(max_length=50, default='sedan')
    capacity = models.PositiveIntegerField(default=4, validators=[MinValueValidator(1)])
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    make = models.CharField(max_length=100, blank=True)
    model = models.CharField(max_length=100, blank=True)
    year = models.PositiveIntegerField(null=True, blank=True)
    color = models.CharField(max_length=50, blank=True)
    vin = models.CharField(max_length=50, blank=True)
    insurance_expiry = models.DateField(null=True, blank=True)
    registration_expiry = models.DateField(null=True, blank=True)
    last_service_date = models.DateField(null=True, blank=True)
    next_service_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    features = models.JSONField(default=list, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['name']
        unique_together = [('organization', 'license_plate')]

    def __str__(self):
        return f"{self.name} ({self.license_plate})"


class Driver(TenantScopedModel):
    """Transport drivers"""
    STATUS_CHOICES = [
        ('on_duty', 'On Duty'),
        ('off_duty', 'Off Duty'),
        ('on_break', 'On Break'),
        ('unavailable', 'Unavailable'),
        ('terminated', 'Terminated'),
    ]

    LICENSE_TYPES = [
        ('B', 'Standard (Car)'),
        ('C1', 'Medium Vehicle'),
        ('D', 'Bus'),
        ('D1', 'Minibus'),
    ]

    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, null=True, blank=True, related_name='transport_drivers'
    )
    vendor_user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='vendor_drivers', limit_choices_to={'role': 'TRANSPORT_VENDOR'}
    )
    vendor_name = models.CharField(max_length=200, blank=True, default='')
    employee = models.OneToOneField(User, on_delete=models.CASCADE, related_name='driver_profile')
    license_number = models.CharField(max_length=50, unique=True)
    license_type = models.CharField(max_length=10, choices=LICENSE_TYPES, default='B')
    license_expiry = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='off_duty')
    phone = models.CharField(max_length=32, blank=True)
    emergency_contact = models.CharField(max_length=200, blank=True)
    emergency_phone = models.CharField(max_length=32, blank=True)
    hire_date = models.DateField(null=True, blank=True)
    last_medical_check = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    assigned_vehicle = models.ForeignKey(TransportVehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_drivers')

    class Meta(TenantScopedModel.Meta):
        ordering = ['employee__first_name', 'employee__last_name']

    def __str__(self):
        return f"{self.employee.full_name} ({self.get_status_display()})"


class TransportTrip(TenantScopedModel):
    """Guest transport trips"""
    STATUS_CHOICES = [
        ('requested', 'Requested'),
        ('quoted', 'Quoted'),
        ('assigned', 'Assigned'),
        ('en_route_pickup', 'En Route to Pickup'),
        ('arrived_pickup', 'Arrived at Pickup'),
        ('in_transit', 'In Transit'),
        ('arrived_dropoff', 'Arrived at Dropoff'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
        ('no_show', 'Guest No-Show'),
    ]

    trip_number = models.CharField(max_length=32, unique=True, db_index=True)
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='transport_trips')
    guest = models.ForeignKey(GuestProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='transport_trips')
    guest_name = models.CharField(max_length=200)
    room_number = models.CharField(max_length=20, blank=True)
    pickup_location = models.CharField(max_length=300)
    dropoff_location = models.CharField(max_length=300)
    pickup_time = models.DateTimeField()
    estimated_dropoff_time = models.DateTimeField(null=True, blank=True)
    passenger_count = models.PositiveIntegerField(default=1)
    flight_number = models.CharField(max_length=20, blank=True)
    flight_time = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='requested', db_index=True)
    vehicle = models.ForeignKey(TransportVehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name='trips')
    vehicle_type_requested = models.CharField(max_length=120, blank=True, default='')
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='trips')
    special_requirements = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    actual_pickup_time = models.DateTimeField(null=True, blank=True)
    actual_dropoff_time = models.DateTimeField(null=True, blank=True)
    fare = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    payment_method = models.CharField(max_length=32, blank=True)
    vendor_name = models.CharField(max_length=200, blank=True, default='')
    billed_charge_event = models.ForeignKey(
        'billing.ChargeEvent', on_delete=models.SET_NULL, null=True, blank=True, related_name='transport_trips'
    )
    billed_at = models.DateTimeField(null=True, blank=True)
    guest_rating = models.PositiveIntegerField(null=True, blank=True)
    guest_feedback = models.TextField(blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ['-pickup_time']
        indexes = [
            models.Index(fields=['property', 'status']),
            models.Index(fields=['driver', 'status']),
            models.Index(fields=['vehicle', 'status']),
            models.Index(fields=['pickup_time', 'status']),
        ]

    def __str__(self):
        return f"Trip {self.trip_number}: {self.pickup_location} -> {self.dropoff_location} ({self.get_status_display()})"
