"""
Tenant-aware Celery background tasks for operational event outbox delivery, retries,
and periodic executive dashboard updates.
"""
import logging
from celery import shared_task

from common.tenancy.tasks import tenant_task, tenant_task_context
from apps.organizations.models import Organization
from .services.events import OperationalEventService

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=10)
@tenant_task
def deliver_operational_event_task(self, event_id: str, organization_id=None, property_id=None):
    """
    Deliver a persisted OperationalEvent within explicit tenant/property context.
    Retries on transient channel-layer/Redis errors.
    """
    ok = OperationalEventService.deliver_event(event_id)
    if not ok:
        raise self.retry(exc=RuntimeError(f"OperationalEvent {event_id} broadcast failed"))
    return {"event_id": str(event_id), "delivered": True}


@shared_task(bind=True)
def retry_pending_outbox_events_task(self, organization_id=None):
    """
    Outbox sweeper task: processes pending/failed OperationalEvents strictly isolated
    per active organization via tenant_task_context.
    """
    if organization_id:
        with tenant_task_context(organization_id, task_name='retry_pending_outbox_events_task') as (org, _):
            return OperationalEventService.retry_pending_events(organization=org)

    summary = {"organizations": 0, "processed": 0, "succeeded": 0, "failed": 0}
    for org_id in Organization.objects.filter(is_active=True).values_list('id', flat=True):
        with tenant_task_context(org_id, task_name='retry_pending_outbox_events_task') as (org, _):
            res = OperationalEventService.retry_pending_events(organization=org)
            summary["organizations"] += 1
            summary["processed"] += res["processed"]
            summary["succeeded"] += res["succeeded"]
            summary["failed"] += res["failed"]
    return summary


@shared_task(bind=True)
@tenant_task
def emit_executive_kpi_snapshot_task(self, trigger: str = 'SCHEDULED_REFRESH', organization_id=None, property_id=None):
    """
    Emit an executive dashboard refresh event computed from live database state
    inside explicit tenant context.
    """
    from apps.rooms.models import Room
    from apps.billing.models import Folio
    from django.db.models import Sum

    org = Organization.objects.get(id=organization_id)
    rooms_qs = Room.objects.filter(property__organization=org)
    folios_qs = Folio.objects.filter(organization=org)
    if property_id:
        rooms_qs = rooms_qs.filter(property_id=property_id)
        folios_qs = folios_qs.filter(property_id=property_id)

    total_rooms = rooms_qs.count()
    occupied = rooms_qs.filter(status='OCCUPIED').count()
    occupancy_pct = round((occupied / total_rooms * 100), 2) if total_rooms > 0 else 0.0
    total_charges = folios_qs.aggregate(total=Sum('total_charges'))['total'] or 0

    ev = OperationalEventService.emit(
        organization=org,
        channel='executive',
        event_type='EXECUTIVE_KPI_UPDATED',
        entity_type='Organization',
        entity_id=org.id,
        payload={
            'trigger': trigger,
            'totalRooms': total_rooms,
            'occupiedRooms': occupied,
            'occupancyRate': occupancy_pct,
            'grossCharges': str(total_charges),
        },
        property_obj=None,
    )
    return {"event_id": str(ev.id) if ev else None, "occupancyRate": occupancy_pct}
