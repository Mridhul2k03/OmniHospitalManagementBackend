"""Domain-local permissions for the operations sub-domains."""
from common.permissions.base import (
    IsDiningStaff,
    IsKitchenStaff,
    IsHousekeepingStaff,
    IsMaintenanceStaff,
    IsSecurityStaff,
    IsCloakroomStaff,
    IsTransportStaff,
    IsSpaStaff,
    IsShareholderReadOnly,
)

__all__ = [
    'IsDiningStaff',
    'IsKitchenStaff',
    'IsHousekeepingStaff',
    'IsMaintenanceStaff',
    'IsSecurityStaff',
    'IsCloakroomStaff',
    'IsTransportStaff',
    'IsSpaStaff',
    'IsShareholderReadOnly',
]
