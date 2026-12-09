"""
Structured audit trail helpers for security, tenancy, and financial mutations.
"""
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from common.context import get_current_request_id, get_current_tenant

audit_logger = logging.getLogger('hmos.audit')


def emit_audit_event(
    action: str,
    resource_type: str,
    resource_id: Any,
    actor: Optional[Any] = None,
    organization: Optional[Any] = None,
    metadata: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Emit a structured, non-sensitive audit log event bound to request and tenant context,
    and persist it to PlatformAuditLog when database state is available.
    Never include passwords, OTPs, secrets, or tokens in `metadata`.
    """
    tenant = organization or get_current_tenant()
    req_id = get_current_request_id() or ''
    is_auth_actor = bool(actor and getattr(actor, 'is_authenticated', False) and getattr(actor, 'pk', None))
    actor_email = getattr(actor, 'email', '') if is_auth_actor else ''

    event = {
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'request_id': req_id or None,
        'organization_id': str(getattr(tenant, 'id', '')) if tenant else None,
        'actor_id': str(getattr(actor, 'id', '')) if is_auth_actor else None,
        'actor_email': actor_email or None,
        'action': action,
        'resource_type': resource_type,
        'resource_id': str(resource_id) if resource_id is not None else '',
        'metadata': metadata or {},
    }
    audit_logger.info(json.dumps(event, default=str))

    try:
        from django.db import connection
        from apps.platform_admin.models import PlatformAuditLog

        if connection.settings_dict.get('NAME'):
            PlatformAuditLog.objects.create(
                request_id=req_id[:64],
                organization=tenant if getattr(tenant, 'pk', None) else None,
                actor=actor if is_auth_actor else None,
                actor_email=actor_email or '',
                action=str(action)[:64],
                resource_type=str(resource_type)[:64],
                resource_id=(str(resource_id) if resource_id is not None else '')[:128],
                ip_address=ip_address,
                metadata=metadata or {},
            )
    except Exception:
        # Never block business requests if audit table is unavailable in unit/unmigrated contexts
        pass

    return event
