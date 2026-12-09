"""
Centralized SaaS Subscription & Entitlement Service (Segment 07).

Evaluates plan entitlements, enforces property/user/room limits and module gates,
manages upgrades/downgrades/suspensions/trials, and computes real MRR/ARR from
configured subscription and financial records without invented defaults.
"""
from decimal import Decimal
from typing import Any, Dict, List, Optional
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from .models import (
    Organization,
    OrganizationSubscription,
    SubscriptionBillingRecord,
    SubscriptionPlan,
)

TIER_RANK = {'STARTER': 1, 'PROFESSIONAL': 2, 'ENTERPRISE': 3}

RECOVERY_SAFE_PATH_PREFIXES = (
    '/api/v1/auth/me/',
    '/api/v1/auth/logout/',
    '/api/v1/auth/refresh/',
    '/api/v1/auth/csrf/',
    '/api/v1/auth/permissions/',
    '/api/v1/auth/switch-tenant/',
    '/api/v1/organizations/switch-plan/',
    '/api/v1/organizations/subscription/',
    '/api/v1/organizations/entitlements/',
)


def _default_modules_for_tier(tier: str) -> List[str]:
    from apps.accounts.capabilities import TIER_MODULES
    return list(TIER_MODULES.get((tier or 'ENTERPRISE').upper(), TIER_MODULES['ENTERPRISE']))


class SubscriptionEntitlementService:
    """Authoritative reader/enforcer for an organization's subscription entitlements."""

    @classmethod
    def get_subscription(cls, org: Optional[Organization]) -> Optional[OrganizationSubscription]:
        if not org:
            return None
        return (
            OrganizationSubscription.objects.select_related('plan')
            .filter(organization=org)
            .first()
        )

    @classmethod
    def get_plan(cls, org: Optional[Organization], sub: Optional[OrganizationSubscription] = None) -> Optional[SubscriptionPlan]:
        if sub and sub.plan:
            return sub.plan
        if not org:
            return None
        return SubscriptionPlan.objects.filter(code=(org.subscription_tier or 'ENTERPRISE').upper(), is_active=True).first()

    @classmethod
    def get_effective_entitlements(cls, org: Optional[Organization]) -> Dict[str, Any]:
        if not org:
            return {
                'tier': None,
                'status': 'NONE',
                'is_accessible': False,
                'is_expired': False,
                'is_trial_expired': False,
                'enabled_modules': [],
                'max_properties': 0,
                'max_users': 0,
                'max_rooms': 0,
                'feature_flags': {},
                'monthly_price': Decimal('0.00'),
                'currency': 'USD',
            }

        now = timezone.now()
        tier = (org.subscription_tier or 'ENTERPRISE').upper()
        sub = cls.get_subscription(org)
        plan = cls.get_plan(org, sub=sub)

        status_val = sub.status if sub else ('ACTIVE' if org.is_active else 'SUSPENDED')
        is_trial_expired = bool(
            sub and sub.status == 'TRIAL' and sub.trial_ends_at and now > sub.trial_ends_at
        )
        is_expired = bool(
            (sub and sub.expires_at and now > sub.expires_at)
            or status_val in ('EXPIRED', 'CANCELLED', 'SUSPENDED')
            or is_trial_expired
        )
        if not org.is_active and status_val == 'ACTIVE':
            status_val = 'SUSPENDED'

        is_accessible = bool(org.is_active and not is_expired and status_val in ('ACTIVE', 'TRIAL', 'PAST_DUE'))

        # Modules: per-tenant override -> configured plan -> tier module structure
        if sub and sub.custom_enabled_modules is not None:
            enabled_modules = list(sub.custom_enabled_modules)
        elif plan and plan.enabled_modules:
            enabled_modules = list(plan.enabled_modules)
        else:
            enabled_modules = _default_modules_for_tier(tier)

        max_properties = (
            sub.custom_max_properties
            if (sub and sub.custom_max_properties is not None)
            else (plan.max_properties if plan else None)
        )
        max_users = (
            sub.custom_max_users
            if (sub and sub.custom_max_users is not None)
            else (plan.max_users if plan else None)
        )
        max_rooms = (
            sub.custom_max_rooms
            if (sub and sub.custom_max_rooms is not None)
            else (plan.max_rooms if plan else None)
        )

        feature_flags = dict(plan.feature_flags) if plan and plan.feature_flags else {}
        if sub and sub.custom_feature_flags:
            feature_flags.update(sub.custom_feature_flags)

        monthly_price = Decimal('0.00')
        if sub and sub.contracted_monthly_amount is not None:
            monthly_price = sub.contracted_monthly_amount
        elif plan:
            if sub and sub.billing_cycle == 'ANNUAL' and plan.annual_price:
                monthly_price = (plan.annual_price / Decimal('12')).quantize(Decimal('0.01'))
            else:
                monthly_price = plan.monthly_price

        return {
            'tier': tier,
            'plan_id': str(plan.id) if plan else None,
            'plan_name': plan.name if plan else tier.title(),
            'status': status_val,
            'billing_cycle': sub.billing_cycle if sub else 'MONTHLY',
            'is_accessible': is_accessible,
            'is_expired': is_expired,
            'is_trial_expired': is_trial_expired,
            'trial_ends_at': sub.trial_ends_at.isoformat() if (sub and sub.trial_ends_at) else None,
            'expires_at': sub.expires_at.isoformat() if (sub and sub.expires_at) else None,
            'enabled_modules': enabled_modules,
            'max_properties': max_properties,
            'max_users': max_users,
            'max_rooms': max_rooms,
            'feature_flags': feature_flags,
            'monthly_price': monthly_price,
            'currency': plan.currency if plan else 'USD',
        }

    @classmethod
    def is_recovery_path(cls, path: str) -> bool:
        return any(path.startswith(prefix) for prefix in RECOVERY_SAFE_PATH_PREFIXES)

    @classmethod
    def is_module_enabled(cls, org: Optional[Organization], module_or_resource: str) -> bool:
        if not org:
            return False
        ent = cls.get_effective_entitlements(org)
        if not ent['is_accessible']:
            return False

        # Core platform/account resources are always permitted for active organizations
        core_always = {'platform', 'organizations', 'users', 'guest_self'}
        if module_or_resource in core_always:
            return True

        alias_map = {
            'properties': 'pms',
            'rooms': 'pms',
            'reservations': 'reservations',
            'frontoffice': 'frontoffice',
            'guests': 'guests',
            'billing': 'billing',
            'payments': 'payments',
            'pricing': 'pricing',
            'loyalty': 'loyalty',
            'corporate': 'corporate',
            'shareholder': 'shareholder',
            'dining': 'dining',
            'kitchen': 'dining',
            'kot': 'dining',
            'housekeeping': 'housekeeping',
            'maintenance': 'maintenance',
            'security': 'security',
            'cloakroom': 'cloakroom',
            'transport': 'transport',
            'spa': 'spa',
            'inventory': 'inventory',
            'events': 'events',
            'channels': 'channels',
            'hr': 'hr',
        }
        mod_key = alias_map.get(module_or_resource, module_or_resource)
        if mod_key == 'dining':
            return 'dining' in ent['enabled_modules'] or 'kot' in ent['enabled_modules']
        return mod_key in ent['enabled_modules']

    @classmethod
    def assert_can_create_property(cls, org: Optional[Organization]) -> None:
        if not org:
            return
        ent = cls.get_effective_entitlements(org)
        if not ent['is_accessible']:
            raise PermissionDenied("Organization subscription is suspended or expired.")
        limit = ent['max_properties']
        if limit is not None:
            from apps.properties.models import Property
            current_count = Property.all_objects.filter(organization=org, is_active=True).count()
            if current_count >= limit:
                raise PermissionDenied(
                    f"Subscription property limit ({limit}) reached for {org.subscription_tier} plan. Upgrade to add more properties."
                )

    @classmethod
    def assert_can_create_user(cls, org: Optional[Organization]) -> None:
        if not org:
            return
        ent = cls.get_effective_entitlements(org)
        if not ent['is_accessible']:
            raise PermissionDenied("Organization subscription is suspended or expired.")
        limit = ent['max_users']
        if limit is not None:
            from apps.accounts.models import User
            current_count = User.objects.filter(organization=org, is_active=True).count()
            if current_count >= limit:
                raise PermissionDenied(
                    f"Subscription user limit ({limit}) reached for {org.subscription_tier} plan. Upgrade to add more users."
                )

    @classmethod
    def assert_can_create_room(cls, org: Optional[Organization]) -> None:
        if not org:
            return
        ent = cls.get_effective_entitlements(org)
        if not ent['is_accessible']:
            raise PermissionDenied("Organization subscription is suspended or expired.")
        limit = ent['max_rooms']
        if limit is not None:
            from apps.rooms.models import Room
            current_count = Room.objects.filter(property__organization=org, is_active=True).count()
            if current_count >= limit:
                raise PermissionDenied(
                    f"Subscription room limit ({limit}) reached for {org.subscription_tier} plan."
                )


class SubscriptionService:
    """Handles upgrades, downgrades, trial provisioning, suspension, and real MRR/ARR calculations."""

    @classmethod
    @transaction.atomic
    def ensure_subscription(cls, org: Organization, status: str = 'ACTIVE', trial_days: Optional[int] = None) -> OrganizationSubscription:
        plan = SubscriptionPlan.objects.filter(code=org.subscription_tier, is_active=True).first()
        sub = OrganizationSubscription.objects.filter(organization=org).first()
        now = timezone.now()
        if sub:
            return sub

        defaults: Dict[str, Any] = {
            'plan': plan,
            'status': 'TRIAL' if trial_days else ('ACTIVE' if org.is_active else 'SUSPENDED'),
            'current_period_start': now,
        }
        if trial_days and trial_days > 0:
            from datetime import timedelta
            defaults['trial_starts_at'] = now
            defaults['trial_ends_at'] = now + timedelta(days=trial_days)
        return OrganizationSubscription.objects.create(organization=org, **defaults)

    @classmethod
    @transaction.atomic
    def change_plan(
        cls,
        org: Organization,
        target_tier: str,
        billing_cycle: Optional[str] = None,
        actor=None,
        check_downgrade_limits: bool = True,
    ) -> OrganizationSubscription:
        tier = (target_tier or '').upper()
        if tier not in TIER_RANK:
            raise ValidationError("Invalid subscription tier. Choose STARTER, PROFESSIONAL, or ENTERPRISE.")

        target_plan = SubscriptionPlan.objects.filter(code=tier, is_active=True).first()
        old_tier = (org.subscription_tier or 'ENTERPRISE').upper()
        sub = cls.ensure_subscription(org)

        if check_downgrade_limits and target_plan:
            if target_plan.max_properties is not None:
                from apps.properties.models import Property
                prop_count = Property.all_objects.filter(organization=org, is_active=True).count()
                if prop_count > target_plan.max_properties:
                    raise ValidationError(
                        f"Cannot downgrade to {tier}: organization currently has {prop_count} active properties (limit {target_plan.max_properties})."
                    )
            if target_plan.max_users is not None:
                from apps.accounts.models import User
                user_count = User.objects.filter(organization=org, is_active=True).count()
                if user_count > target_plan.max_users:
                    raise ValidationError(
                        f"Cannot downgrade to {tier}: organization currently has {user_count} active users (limit {target_plan.max_users})."
                    )

        now = timezone.now()
        is_upgrade = TIER_RANK.get(tier, 3) >= TIER_RANK.get(old_tier, 3)

        org.subscription_tier = tier
        if not org.is_active:
            org.is_active = True
        org.save(update_fields=['subscription_tier', 'is_active', 'updated_at'])

        sub.plan = target_plan
        sub.status = 'ACTIVE'
        if billing_cycle and billing_cycle.upper() in ('MONTHLY', 'ANNUAL', 'CUSTOM'):
            sub.billing_cycle = billing_cycle.upper()
        if is_upgrade:
            sub.upgraded_at = now
        else:
            sub.downgraded_at = now
        sub.save()

        emit_audit_event(
            action='SUBSCRIPTION_PLAN_CHANGED',
            actor=actor,
            organization=org,
            resource_type='OrganizationSubscription',
            resource_id=str(sub.id),
            metadata={'from_tier': old_tier, 'to_tier': tier, 'direction': 'upgrade' if is_upgrade else 'downgrade'},
        )
        return sub

    @classmethod
    @transaction.atomic
    def set_organization_active(cls, org: Organization, is_active: bool, actor=None, reason: str = '') -> Organization:
        now = timezone.now()
        org.is_active = is_active
        org.save(update_fields=['is_active', 'updated_at'])

        sub = OrganizationSubscription.objects.filter(organization=org).first()
        if sub:
            if is_active:
                sub.status = 'ACTIVE'
                sub.suspended_at = None
            else:
                sub.status = 'SUSPENDED'
                sub.suspended_at = now
            sub.save(update_fields=['status', 'suspended_at', 'updated_at'])

        emit_audit_event(
            action='TENANT_ACTIVATED' if is_active else 'TENANT_SUSPENDED',
            actor=actor,
            organization=org,
            resource_type='Organization',
            resource_id=str(org.id),
            metadata={'reason': reason} if reason else {},
        )
        return org

    @classmethod
    def compute_platform_revenue_metrics(cls) -> Dict[str, Any]:
        """
        Compute authoritative MRR, ARR, and recognized revenue strictly from active
        configured subscriptions/plans and PAID financial billing records.
        Returns 0.00 when no paid subscriptions or billing records exist.
        """
        now = timezone.now()
        mrr = Decimal('0.00')
        paying_tenants = 0
        trial_tenants = 0

        active_subs = OrganizationSubscription.objects.select_related('plan', 'organization').filter(
            organization__is_active=True,
        )
        seen_org_ids = set()
        for sub in active_subs:
            seen_org_ids.add(sub.organization_id)
            if sub.expires_at and now > sub.expires_at:
                continue
            if sub.status == 'TRIAL':
                if not sub.trial_ends_at or now <= sub.trial_ends_at:
                    trial_tenants += 1
                continue
            if sub.status not in ('ACTIVE', 'PAST_DUE'):
                continue

            monthly_amt = Decimal('0.00')
            if sub.contracted_monthly_amount is not None:
                monthly_amt = sub.contracted_monthly_amount
            elif sub.plan:
                if sub.billing_cycle == 'ANNUAL' and sub.plan.annual_price:
                    monthly_amt = (sub.plan.annual_price / Decimal('12')).quantize(Decimal('0.01'))
                else:
                    monthly_amt = sub.plan.monthly_price

            if monthly_amt > 0:
                paying_tenants += 1
                mrr += monthly_amt

        # Also check any active organizations with a configured SubscriptionPlan even if OrganizationSubscription row wasn't created yet
        plans_by_code = {p.code: p for p in SubscriptionPlan.objects.filter(is_active=True)}
        for org in Organization.objects.filter(is_active=True).exclude(id__in=seen_org_ids):
            plan = plans_by_code.get((org.subscription_tier or '').upper())
            if plan and plan.monthly_price > 0:
                paying_tenants += 1
                mrr += plan.monthly_price

        arr = (mrr * Decimal('12')).quantize(Decimal('0.01'))
        recognized_revenue = (
            SubscriptionBillingRecord.objects.filter(status='PAID').aggregate(total=Sum('amount'))['total']
            or Decimal('0.00')
        )

        return {
            'mrr': float(mrr.quantize(Decimal('0.01'))),
            'arr': float(arr),
            'recognized_subscription_revenue': float(recognized_revenue),
            'paying_tenants': paying_tenants,
            'trial_tenants': trial_tenants,
        }
