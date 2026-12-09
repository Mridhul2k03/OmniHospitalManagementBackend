"""Inventory Stock, Stock Movements, Departmental Consumption, and Procurement PO views."""
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from common.permissions.base import HasResourcePermission, IsShareholderReadOnly
from ..models import PurchaseOrder
from ..selectors import (
    get_purchase_orders_for_user,
    get_stock_items_for_user,
    get_stock_movements_for_user,
)
from ..serializers import (
    serialize_purchase_order,
    serialize_stock_item,
    serialize_stock_movement,
)
from ..services import InventoryService, ProcurementService
from .helpers import _is_uuid, _require_org


class InventoryStockView(APIView):
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('inventory'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        qs = get_stock_items_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
            category=request.query_params.get("category"),
            low_stock_only=str(request.query_params.get("lowStockOnly", "")).lower() in ("1", "true"),
        )
        if pk:
            item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(sku=pk).first()
            if not item:
                return Response({"error": "Stock item not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, item)
            return Response(serialize_stock_item(item))
        return Response([serialize_stock_item(i) for i in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        item = InventoryService.create_item(org, request.user, request.data, request=request)
        return Response(serialize_stock_item(item), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        org, err = _require_org(request)
        if err:
            return err
        target_id = pk or request.data.get("id") or request.data.get("itemId")
        if not target_id or not _is_uuid(target_id):
            return Response({"error": "Stock item not found"}, status=status.HTTP_404_NOT_FOUND)
        item = InventoryService.adjust_stock(
            organization=org,
            item_id=target_id,
            new_stock=request.data.get("currentStock"),
            delta=request.data.get("delta"),
            reason=request.data.get("reason", "Manual adjustment"),
            user=request.user,
            idempotency_key=request.data.get("idempotencyKey") or request.data.get("idempotency_key") or "",
            reference=request.data.get("reference", ""),
        )
        if not item:
            return Response({"error": "Stock item not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(serialize_stock_item(item))


class InventoryStockConsumeView(APIView):
    """Controlled departmental stock consumption endpoint (Dining/Kitchen/Housekeeping/Maintenance)."""
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('inventory'), IsShareholderReadOnly]
    action = 'consume'

    def post(self, request, pk=None):
        org, err = _require_org(request)
        if err:
            return err
        if not pk or not _is_uuid(pk):
            return Response({"error": "Stock item not found"}, status=status.HTTP_404_NOT_FOUND)
        qty = request.data.get("quantity")
        if qty is None:
            return Response({"error": "quantity is required."}, status=status.HTTP_400_BAD_REQUEST)
        item = InventoryService.consume_stock(
            organization=org,
            item_id=pk,
            quantity=qty,
            department=request.data.get("department", "dining"),
            reference=request.data.get("reference", ""),
            reason=request.data.get("reason", "Department consumption"),
            user=request.user,
            idempotency_key=request.data.get("idempotencyKey") or request.data.get("idempotency_key") or "",
        )
        if not item:
            return Response({"error": "Stock item not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(serialize_stock_item(item), status=status.HTTP_200_OK)


class InventoryMovementsView(APIView):
    """Auditable stock movement ledger read endpoint."""
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('inventory'), IsShareholderReadOnly]

    def get(self, request):
        qs = get_stock_movements_for_user(
            request.user,
            item_id=request.query_params.get("itemId"),
            movement_type=request.query_params.get("movementType"),
            property_id=request.query_params.get("propertyId"),
        )
        return Response([serialize_stock_movement(m) for m in qs])


class InventoryPurchaseOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('inventory'), IsShareholderReadOnly]

    def get(self, request, pk=None):
        qs = get_purchase_orders_for_user(
            request.user,
            status_filter=request.query_params.get("status"),
            property_id=request.query_params.get("propertyId"),
        )
        if pk:
            po = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(po_number=pk).first()
            if not po:
                return Response({"error": "Purchase order not found"}, status=status.HTTP_404_NOT_FOUND)
            self.check_object_permissions(request, po)
            return Response(serialize_purchase_order(po))
        return Response([serialize_purchase_order(po) for po in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        po = ProcurementService.create_purchase_order(org, request.user, request.data, request=request)
        return Response(serialize_purchase_order(po), status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = PurchaseOrder.objects.for_user(request.user)
        po = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(po_number=pk).first()
        if not po:
            return Response({"error": "Purchase order not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, po)
        new_status = request.data.get("status")
        if not new_status:
            return Response({"error": "status is required."}, status=status.HTTP_400_BAD_REQUEST)
        updated = ProcurementService.transition_po_status(
            po,
            new_status=new_status,
            actor=request.user,
            notes=request.data.get("notes"),
        )
        return Response(serialize_purchase_order(updated))


class InventoryPurchaseOrderReceiveView(APIView):
    """Goods Receipt workflow endpoint updating StockItem quantities atomically."""
    permission_classes = [permissions.IsAuthenticated, HasResourcePermission('inventory'), IsShareholderReadOnly]

    def post(self, request, pk=None):
        qs = PurchaseOrder.objects.for_user(request.user)
        po = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(po_number=pk).first()
        if not po:
            return Response({"error": "Purchase order not found"}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, po)
        updated = ProcurementService.receive_purchase_order(
            po,
            actor=request.user,
            notes=request.data.get("notes"),
        )
        return Response(serialize_purchase_order(updated), status=status.HTTP_200_OK)
