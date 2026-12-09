"""
Dynamic pricing service with real occupancy calculations, deterministic rule priority,
conflict detection, and manual override validation.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Optional

from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from common.auditing import emit_audit_event
from common.finance import quantize_money
from common.tenancy.access import filter_queryset_by_property_scope
from apps.rooms.models import Room, RoomType
from .models import DemandBand, DynamicPricingRule
from .selectors import get_active_rules_for_room_type


class DynamicPricingService:
    """
    Deterministic Rule Precedence for a RoomType on `target_date`:
    1. Active manual override (`is_manual_override=True`, `manual_override_rate` set)
    2. Lowest numeric `priority` (e.g. priority 10 beats 100) within effective date window
    3. Most recently updated rule tie-breaker
    4. Fallback: demand band calculated from actual room occupancy
    """

    BAND_MULTIPLIERS = {
        DemandBand.SURGE: Decimal('1.25'),
        DemandBand.HIGH: Decimal('1.15'),
        DemandBand.NORMAL: Decimal('1.00'),
        DemandBand.LOW: Decimal('0.90'),
    }

    @staticmethod
    def compute_room_type_occupancy(room_type: RoomType) -> Dict[str, Any]:
        qs = Room.objects.filter(room_type=room_type)
        total = qs.count()
        occupied = qs.filter(status='OCCUPIED').count()
        pct = round((occupied / total) * 100, 1) if total > 0 else 0.0
        return {'total_rooms': total, 'occupied_rooms': occupied, 'occupancy_pct': pct}

    @classmethod
    def classify_occupancy_band(cls, occupancy_pct: float, total_rooms: int) -> str:
        if total_rooms == 0:
            return DemandBand.NORMAL
        if occupancy_pct >= 85.0:
            return DemandBand.SURGE
        if occupancy_pct >= 70.0:
            return DemandBand.HIGH
        if occupancy_pct >= 40.0:
            return DemandBand.NORMAL
        return DemandBand.LOW

    @classmethod
    def compute_demand_band_summary(cls, user, rules_qs) -> Dict[str, Any]:
        rooms_qs = filter_queryset_by_property_scope(
            Room.objects.select_related('property'), user
        )
        total_rooms = rooms_qs.count()
        occupied_rooms = rooms_qs.filter(status='OCCUPIED').count()
        occupancy = round((occupied_rooms / total_rooms) * 100, 1) if total_rooms > 0 else 0.0

        active_rule = rules_qs.filter(is_active=True).order_by('-is_manual_override', 'priority', '-surge_multiplier').first()
        if active_rule:
            active_band = active_rule.demand_band
            recommended_multiplier = float(active_rule.surge_multiplier)
        else:
            active_band = cls.classify_occupancy_band(occupancy, total_rooms)
            recommended_multiplier = float(cls.BAND_MULTIPLIERS[active_band])

        velocity = (
            'high' if active_band in (DemandBand.SURGE, DemandBand.HIGH)
            else ('normal' if active_band == DemandBand.NORMAL else 'low')
        )
        return {
            'hasRoomInventory': total_rooms > 0,
            'totalRooms': total_rooms,
            'occupiedRooms': occupied_rooms,
            'currentOccupancy': occupancy,
            'velocityPace': velocity,
            'activeBand': active_band,
            'recommendedSurgeMultiplier': recommended_multiplier,
        }

    @classmethod
    def validate_rule_attributes(cls, organization, attrs: Dict[str, Any], instance: Optional[DynamicPricingRule] = None):
        room_type = attrs.get('room_type', getattr(instance, 'room_type', None))
        demand_band = attrs.get('demand_band', getattr(instance, 'demand_band', DemandBand.NORMAL))
        priority = attrs.get('priority', getattr(instance, 'priority', 100))
        is_active = attrs.get('is_active', getattr(instance, 'is_active', True))
        surge = attrs.get('surge_multiplier', getattr(instance, 'surge_multiplier', Decimal('1.00')))
        eff_from = attrs.get('effective_from', getattr(instance, 'effective_from', None))
        eff_to = attrs.get('effective_to', getattr(instance, 'effective_to', None))
        min_rate = attrs.get('min_rate', getattr(instance, 'min_rate', None))
        max_rate = attrs.get('max_rate', getattr(instance, 'max_rate', None))
        is_override = attrs.get('is_manual_override', getattr(instance, 'is_manual_override', False))
        override_rate = attrs.get('manual_override_rate', getattr(instance, 'manual_override_rate', None))

        if surge is None or Decimal(str(surge)) <= Decimal('0.00'):
            raise ValidationError("surge_multiplier must be greater than zero.")
        if priority is None or int(priority) < 1:
            raise ValidationError("priority must be >= 1.")
        if eff_from and eff_to and eff_from > eff_to:
            raise ValidationError("effective_from cannot be after effective_to.")
        if min_rate is not None and Decimal(str(min_rate)) < Decimal('0.00'):
            raise ValidationError("min_rate cannot be negative.")
        if max_rate is not None and Decimal(str(max_rate)) < Decimal('0.00'):
            raise ValidationError("max_rate cannot be negative.")
        if min_rate is not None and max_rate is not None and Decimal(str(min_rate)) > Decimal(str(max_rate)):
            raise ValidationError("min_rate cannot exceed max_rate.")
        if is_override:
            if override_rate is None or Decimal(str(override_rate)) < Decimal('0.00'):
                raise ValidationError("manual_override_rate must be a non-negative amount when manual override is enabled.")

        # Detect priority conflict: active rule for same room_type, demand_band, and priority
        if room_type and is_active:
            conflict_qs = DynamicPricingRule.objects.filter(
                organization=organization,
                room_type=room_type,
                demand_band=demand_band,
                priority=int(priority),
                is_active=True,
            )
            if instance is not None:
                conflict_qs = conflict_qs.exclude(pk=instance.pk)
            if eff_from and eff_to:
                conflict_qs = conflict_qs.filter(
                    (Q(effective_from__isnull=True) | Q(effective_from__lte=eff_to))
                    & (Q(effective_to__isnull=True) | Q(effective_to__gte=eff_from))
                )
            if conflict_qs.exists():
                raise ValidationError(
                    f"Pricing rule conflict: active rule already exists for '{room_type.name}' "
                    f"({demand_band}) at priority {priority}."
                )

    @classmethod
    def resolve_effective_rate(cls, room_type: RoomType, target_date: Optional[date] = None) -> Dict[str, Any]:
        target = target_date or date.today()
        org = room_type.property.organization
        rules = list(get_active_rules_for_room_type(org, room_type, target_date=target))
        occ = cls.compute_room_type_occupancy(room_type)
        base = quantize_money(Decimal(str(room_type.base_price or '0.00')))

        if rules:
            winning = rules[0]
            rate = quantize_money(Decimal(str(winning.calculated_rate)))
            return {
                'roomTypeId': str(room_type.id),
                'roomTypeName': room_type.name,
                'propertyId': str(room_type.property_id),
                'baseRate': float(base),
                'effectiveRate': float(rate),
                'winningRuleId': str(winning.id),
                'resolutionSource': 'manual_override' if winning.is_manual_override else f'rule_priority_{winning.priority}',
                'demandBand': winning.demand_band,
                'occupancyPct': occ['occupancy_pct'],
                'conflictCount': max(0, len(rules) - 1),
            }

        band = cls.classify_occupancy_band(occ['occupancy_pct'], occ['total_rooms'])
        mult = cls.BAND_MULTIPLIERS[band]
        rate = quantize_money(base * mult)
        return {
            'roomTypeId': str(room_type.id),
            'roomTypeName': room_type.name,
            'propertyId': str(room_type.property_id),
            'baseRate': float(base),
            'effectiveRate': float(rate),
            'winningRuleId': None,
            'resolutionSource': 'live_occupancy_band',
            'demandBand': band,
            'occupancyPct': occ['occupancy_pct'],
            'conflictCount': 0,
        }

    @classmethod
    @transaction.atomic
    def apply_manual_override(cls, organization, user, rule: DynamicPricingRule, override_rate, reason: str = ''):
        try:
            dec_rate = quantize_money(Decimal(str(override_rate)))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError("overrideRate must be a valid numeric amount.")
        if dec_rate < Decimal('0.00'):
            raise ValidationError("overrideRate cannot be negative.")

        locked = DynamicPricingRule.objects.select_for_update().get(pk=rule.pk)
        locked.is_manual_override = True
        locked.manual_override_rate = dec_rate
        locked.override_reason = (reason or 'Revenue manager manual override')[:255]
        locked.save()

        emit_audit_event(
            action='PRICING_MANUAL_OVERRIDE_APPLIED',
            resource_type='DynamicPricingRule',
            resource_id=locked.id,
            actor=user,
            organization=organization,
            metadata={'room_type_id': str(locked.room_type_id), 'override_rate': str(dec_rate)},
        )
        return locked

    @classmethod
    @transaction.atomic
    def revoke_manual_override(cls, organization, user, rule: DynamicPricingRule):
        locked = DynamicPricingRule.objects.select_for_update().get(pk=rule.pk)
        locked.is_manual_override = False
        locked.manual_override_rate = None
        locked.override_reason = ''
        locked.save()

        emit_audit_event(
            action='PRICING_MANUAL_OVERRIDE_REVOKED',
            resource_type='DynamicPricingRule',
            resource_id=locked.id,
            actor=user,
            organization=organization,
            metadata={'room_type_id': str(locked.room_type_id)},
        )
        return locked
