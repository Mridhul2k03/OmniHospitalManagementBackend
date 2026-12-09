"""Reusable reservation query selectors."""
from datetime import date


def filter_today_arrivals(queryset):
    return queryset.filter(
        check_in_date=date.today(),
        status__in=['CONFIRMED', 'PENDING'],
    ).select_related('guest', 'property')


def filter_today_departures(queryset):
    return queryset.filter(
        check_out_date=date.today(),
        status='IN_HOUSE',
    ).select_related('guest', 'property')


def filter_in_house(queryset):
    return queryset.filter(status='IN_HOUSE').select_related('guest', 'property')
