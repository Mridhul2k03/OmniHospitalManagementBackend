"""
Django Unfold Dashboard Callback for HMOS Admin Console.
Populates live multi-tenant KPIs and operational snapshots.
"""
from decimal import Decimal
from django.db.models import Sum


def dashboard_callback(request, context):
    from apps.organizations.models import Organization
    from apps.properties.models import Property
    from apps.rooms.models import Room
    from apps.reservations.models import Reservation
    from apps.billing.models import Folio
    from apps.payments.models import Payment
    from apps.operations.models import KOTTicket, MaintenanceTicket

    total_orgs = Organization.objects.filter(is_active=True).count()
    total_properties = Property.objects.filter(is_active=True).count()
    total_rooms = Room.objects.filter(is_active=True).count()
    occupied_rooms = Room.objects.filter(is_active=True, status='OCCUPIED').count()
    active_reservations = Reservation.objects.filter(status__in=['CONFIRMED', 'IN_HOUSE', 'CHECKED_IN']).count()
    open_folios = Folio.objects.filter(status='OPEN').count()
    total_paid = Payment.objects.filter(status__in=['PAID', 'PARTIALLY_REFUNDED']).aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')
    active_kots = KOTTicket.objects.filter(status__in=['new', 'acknowledged', 'preparing', 'ready']).count()
    open_maintenance = MaintenanceTicket.objects.filter(status__in=['open', 'triaged', 'assigned', 'in_progress']).count()

    context.update({
        'hmos_kpis': [
            {
                'title': 'Active Organizations',
                'value': total_orgs,
                'subtitle': f'{total_properties} active properties',
                'icon': 'apartment',
            },
            {
                'title': 'Room Occupancy',
                'value': f'{occupied_rooms} / {total_rooms}',
                'subtitle': 'Occupied vs active rooms',
                'icon': 'bed',
            },
            {
                'title': 'Active Reservations',
                'value': active_reservations,
                'subtitle': f'{open_folios} open guest folios',
                'icon': 'event_available',
            },
            {
                'title': 'Collected Payments',
                'value': f'${total_paid:,.2f}',
                'subtitle': f'{active_kots} active KOTs • {open_maintenance} open tickets',
                'icon': 'payments',
            },
        ]
    })
    return context
