"""Inventory & Procurement query selectors."""
from ..models import PurchaseOrder, StockItem, StockMovement


def get_stock_items_for_user(user, property_id=None, status_filter=None, category=None, low_stock_only=False):
    qs = StockItem.objects.for_user(user).select_related('property', 'category')
    if property_id:
        qs = qs.filter(property_id=property_id)
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    if category:
        qs = qs.filter(category__name__iexact=category)
    if low_stock_only:
        qs = qs.filter(status__in=('low_stock', 'reorder_required', 'out_of_stock'))
    return qs


def get_stock_movements_for_user(user, item_id=None, movement_type=None, property_id=None):
    qs = StockMovement.objects.for_user(user).select_related('property', 'stock_item', 'performed_by')
    if item_id:
        qs = qs.filter(stock_item_id=item_id)
    if movement_type and movement_type.lower() not in ('all', ''):
        qs = qs.filter(movement_type=movement_type.upper())
    if property_id:
        qs = qs.filter(property_id=property_id)
    return qs


def get_purchase_orders_for_user(user, status_filter=None, property_id=None):
    qs = PurchaseOrder.objects.for_user(user).select_related('property', 'ordered_by', 'received_by').prefetch_related('items__stock_item')
    if status_filter and status_filter.lower() not in ('all', ''):
        qs = qs.filter(status=status_filter)
    if property_id:
        qs = qs.filter(property_id=property_id)
    return qs
