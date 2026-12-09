"""Corporate governance and shareholder portal query selectors."""
from common.tenancy.access import (
    filter_queryset_by_property_scope,
    resolve_effective_organization,
)
from apps.properties.models import Property
from .models import (
    DividendDistribution,
    ExecutiveAssignment,
    FinancialReport,
    ShareholderProfile,
)


def get_authorized_corporate_properties(user):
    """
    Resolve authorized properties for corporate dashboards & analytics:
    - Enforces organization and assigned_properties scoping
    - Applies active ExecutiveAssignment.assigned_regions if configured for the user
    - Applies ShareholderProfile.authorized_properties when explicitly defined for SHAREHOLDER users
    """
    org = resolve_effective_organization(user)
    if not org:
        return Property.objects.none()

    qs = filter_queryset_by_property_scope(
        Property.objects.for_user(user),
        user,
        property_field='self',
    )

    role = getattr(user, 'role', '')
    if not getattr(user, 'is_superuser', False) and role not in ('SUPER_ADMIN', 'ORG_ADMIN'):
        if role == 'SHAREHOLDER':
            profile = ShareholderProfile.objects.filter(user=user, organization=org).first()
            if profile and profile.authorized_properties.exists():
                qs = qs.filter(id__in=profile.authorized_properties.values_list('id', flat=True))
        else:
            exec_assign = ExecutiveAssignment.objects.filter(
                user=user, organization=org, is_active=True
            ).prefetch_related('assigned_regions').first()
            if exec_assign and exec_assign.assigned_regions.exists():
                qs = qs.filter(region_id__in=exec_assign.assigned_regions.values_list('id', flat=True))

    return qs.select_related('region')


def get_shareholder_profile_for_user(user):
    org = resolve_effective_organization(user)
    if not org or not getattr(user, 'is_authenticated', False):
        return None
    return ShareholderProfile.objects.filter(user=user, organization=org).select_related('user').first()


def get_shareholder_dividends_for_user(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return DividendDistribution.objects.none()
    org = resolve_effective_organization(user)
    if not org:
        return DividendDistribution.objects.none()
    if getattr(user, 'is_superuser', False) or getattr(user, 'role', '') in ('SUPER_ADMIN', 'ORG_ADMIN', 'ACCOUNTANT'):
        return DividendDistribution.objects.filter(shareholder__organization=org).select_related('shareholder__user')
    if getattr(user, 'role', '') == 'SHAREHOLDER':
        return DividendDistribution.objects.filter(
            shareholder__user=user,
            shareholder__organization=org,
        ).select_related('shareholder__user')
    return DividendDistribution.objects.none()


def get_financial_reports_for_user(user):
    qs = FinancialReport.objects.for_user(user)
    if getattr(user, 'role', '') == 'SHAREHOLDER' and not getattr(user, 'is_superuser', False):
        qs = qs.filter(is_certified=True)
    return qs
