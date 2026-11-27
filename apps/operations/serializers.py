"""
Serializers for persistent Operations models, preserving camelCase API contracts.
"""
from rest_framework import serializers
from .models import (
    DiningTable, MenuItem, HousekeepingTask, LostAndFoundItem,
    MaintenanceTicket, TransportVehicle, Driver, TransportTrip,
    StockItem, PurchaseOrder, SpaService, SpaAppointment,
    SecurityGateLog, CloakroomTicket, BanquetVenue, BanquetEvent,
    OTAChannel, ChannelMapping, StaffAttendance,
)


def serialize_dining_table(table: DiningTable) -> dict:
    active_order = table.orders.filter(status__in=['draft', 'sent', 'preparing', 'ready', 'served', 'billing']).first()
    return {
        "id": str(table.id),
        "tableNumber": table.table_number,
        "section": table.section.name if table.section else "Main Dining Hall",
        "capacity": table.capacity,
        "status": table.status,
        "currentServer": table.current_server.full_name if table.current_server else "Staff",
        "activeOrderId": str(active_order.id) if active_order else None,
    }


def serialize_menu_item(item: MenuItem) -> dict:
    return {
        "id": str(item.id),
        "name": item.name,
        "category": item.category.name if item.category else "Mains",
        "price": float(item.price),
        "station": item.station,
        "isAvailable": item.is_available,
    }


def serialize_housekeeping_task(task: HousekeepingTask) -> dict:
    attendant = task.assigned_to.full_name if task.assigned_to else "Unassigned"
    return {
        "id": str(task.id),
        "roomId": str(task.room_id),
        "roomNumber": task.room.room_number if task.room else "",
        "floorNumber": task.room.floor.floor_number if task.room and task.room.floor else 1,
        "roomTypeName": task.room.room_type.name if task.room and task.room.room_type else "",
        "taskType": task.task_type.code if task.task_type else "turnover",
        "status": task.status,
        "priority": task.priority,
        "assignedAttendantName": attendant,
        "assignedTo": attendant,
        "startedAt": task.started_at.isoformat() if task.started_at else None,
        "completedAt": task.completed_at.isoformat() if task.completed_at else None,
        "checklist": task.checklist or [],
        "notes": task.inspection_notes,
    }


def serialize_lost_found(item: LostAndFoundItem) -> dict:
    finder = item.found_by.full_name if item.found_by else (item.guest_name or "Staff")
    return {
        "id": str(item.id),
        "itemId": item.item_id,
        "itemDescription": item.description,
        "category": item.category,
        "locationFound": item.location_found,
        "foundLocation": item.location_found,
        "status": item.status,
        "finderName": finder,
        "foundBy": finder,
        "dateFound": item.found_at.strftime("%Y-%m-%d") if item.found_at else "",
        "foundDate": item.found_at.strftime("%Y-%m-%d") if item.found_at else "",
        "claimantName": item.claimed_guest_name,
        "claimedAt": item.claimed_at.isoformat() if item.claimed_at else None,
    }


def serialize_maintenance_ticket(ticket: MaintenanceTicket) -> dict:
    return {
        "id": str(ticket.id),
        "ticketNumber": ticket.ticket_number,
        "propertyId": str(ticket.property_id),
        "roomNumber": ticket.room.room_number if ticket.room else "",
        "area": ticket.area,
        "title": ticket.title,
        "description": ticket.description,
        "priority": ticket.priority,
        "status": ticket.status,
        "category": ticket.category.code if ticket.category else "general",
        "assignedTechnician": ticket.assigned_to.full_name if ticket.assigned_to else "Unassigned",
        "technicianId": str(ticket.assigned_to_id) if ticket.assigned_to_id else None,
        "resolutionNotes": ticket.resolution_notes,
        "createdAt": ticket.created_at.isoformat() if ticket.created_at else None,
    }


def serialize_transport_trip(trip: TransportTrip) -> dict:
    return {
        "id": str(trip.id),
        "tripNumber": trip.trip_number,
        "propertyId": str(trip.property_id),
        "guestName": trip.guest_name,
        "roomNumber": trip.room_number,
        "pickupLocation": trip.pickup_location,
        "dropoffLocation": trip.dropoff_location,
        "pickupTime": trip.pickup_time.isoformat() if trip.pickup_time else None,
        "passengerCount": trip.passenger_count,
        "flightNumber": trip.flight_number,
        "status": trip.status,
        "vehicleId": str(trip.vehicle_id) if trip.vehicle_id else None,
        "vehicleName": trip.vehicle.name if trip.vehicle else "Unassigned",
        "driverId": str(trip.driver_id) if trip.driver_id else None,
        "driverName": trip.driver.employee.full_name if trip.driver and trip.driver.employee else "Unassigned",
    }


def serialize_stock_item(item: StockItem) -> dict:
    return {
        "id": str(item.id),
        "sku": item.sku,
        "name": item.name,
        "category": item.category.name if item.category else "General",
        "currentStock": float(item.current_stock),
        "reorderPoint": float(item.reorder_point),
        "unit": item.unit,
        "unitCost": float(item.unit_cost),
        "storeLocation": item.store_location,
        "status": item.status,
    }


def serialize_purchase_order(po: PurchaseOrder) -> dict:
    first_item = po.items.select_related('stock_item').first()
    return {
        "id": str(po.id),
        "poNumber": po.po_number,
        "itemId": str(first_item.stock_item_id) if first_item else None,
        "itemName": first_item.stock_item.name if first_item else po.supplier_name,
        "quantity": float(first_item.quantity) if first_item else 0,
        "supplierName": po.supplier_name,
        "totalAmount": float(po.total_amount),
        "status": po.status,
        "createdAt": po.created_at.isoformat() if po.created_at else None,
    }


def serialize_spa_service(svc: SpaService) -> dict:
    return {
        "id": str(svc.id),
        "propertyId": str(svc.property_id) if svc.property_id else None,
        "category": svc.category,
        "name": svc.name,
        "durationMinutes": svc.duration_minutes,
        "price": float(svc.price),
        "description": svc.description,
    }


def serialize_spa_appointment(apt: SpaAppointment) -> dict:
    return {
        "id": str(apt.id),
        "propertyId": str(apt.property_id) if apt.property_id else None,
        "guestName": apt.guest_name,
        "roomNumber": apt.room_number,
        "serviceName": apt.service_name,
        "therapistName": apt.therapist_name,
        "scheduledDateTime": apt.scheduled_datetime,
        "durationMinutes": apt.duration_minutes,
        "amount": float(apt.amount),
        "status": apt.status,
    }


def serialize_gate_log(entry: SecurityGateLog) -> dict:
    return {
        "id": str(entry.id),
        "propertyId": str(entry.property_id) if entry.property_id else None,
        "visitorName": entry.visitor_name,
        "purpose": entry.purpose,
        "hostOrDestination": entry.host_or_destination,
        "entryTime": entry.entry_time,
        "exitTime": entry.exit_time,
        "badgeNumber": entry.badge_number,
        "vehiclePlate": entry.vehicle_plate,
        "status": entry.status,
    }


def serialize_cloakroom_ticket(tkt: CloakroomTicket) -> dict:
    return {
        "id": str(tkt.id),
        "ticketNumber": tkt.ticket_number,
        "propertyId": str(tkt.property_id) if tkt.property_id else None,
        "ownerName": tkt.owner_name,
        "roomNumber": tkt.room_number,
        "contactPhone": tkt.contact_phone,
        "itemCount": tkt.item_count,
        "itemDescriptions": tkt.item_descriptions,
        "storageRackLocation": tkt.storage_rack_location,
        "issuedAt": tkt.issued_at_display or (tkt.created_at.strftime("%Y-%m-%d %H:%M") if tkt.created_at else ""),
        "releasedAt": tkt.released_at_display,
        "status": tkt.status,
    }


def serialize_banquet_venue(venue: BanquetVenue) -> dict:
    return {
        "id": str(venue.id),
        "propertyId": str(venue.property_id) if venue.property_id else None,
        "name": venue.name,
        "capacityCocktail": venue.capacity_cocktail,
        "capacityBanquet": venue.capacity_banquet,
        "capacityTheatre": venue.capacity_theatre,
        "hourlyRate": float(venue.hourly_rate),
        "amenities": venue.amenities or [],
    }


def serialize_banquet_event(ev: BanquetEvent) -> dict:
    return {
        "id": str(ev.id),
        "propertyId": str(ev.property_id) if ev.property_id else None,
        "title": ev.title,
        "clientName": ev.client_name,
        "clientContact": ev.client_contact,
        "venueId": str(ev.venue_id) if ev.venue_id else None,
        "venueName": ev.venue.name if ev.venue else ev.venue_name,
        "startDate": ev.start_date,
        "endDate": ev.end_date,
        "attendeeCount": ev.attendee_count,
        "eventType": ev.event_type,
        "status": ev.status,
        "totalRevenue": float(ev.total_revenue),
        "roomBlockId": ev.room_block_id,
    }


def serialize_ota_channel(ch: OTAChannel) -> dict:
    return {
        "id": str(ch.id),
        "propertyId": str(ch.property_id) if ch.property_id else None,
        "channelName": ch.channel_name,
        "status": ch.status,
        "lastSyncAt": ch.last_sync_at,
        "syncedRoomTypesCount": ch.synced_room_types_count,
        "pendingErrorsCount": ch.pending_errors_count,
    }


def serialize_channel_mapping(m: ChannelMapping) -> dict:
    return {
        "id": str(m.id),
        "channelId": str(m.channel_id),
        "pmsRoomTypeId": m.pms_room_type_id,
        "pmsName": m.pms_name,
        "otaRoomCode": m.ota_room_code,
        "rateMultiplier": float(m.rate_multiplier),
        "status": m.status,
    }


def serialize_staff_attendance(s: StaffAttendance) -> dict:
    return {
        "id": str(s.id),
        "name": s.name,
        "department": s.department,
        "role": s.role,
        "shift": s.shift,
        "clockInTime": s.clock_in_time,
        "status": s.status,
    }
