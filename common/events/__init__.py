"""Domain event contracts and lightweight dispatcher utilities."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict


@dataclass(frozen=True)
class DomainEvent:
    """Base immutable domain event representation."""
    name: str
    organization_id: str
    entity_type: str = ''
    entity_id: str = ''
    payload: Dict[str, Any] = field(default_factory=dict)
    occurred_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
