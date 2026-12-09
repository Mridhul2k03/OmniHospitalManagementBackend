"""Restaurant POS API views: tables, menu items, dining orders, status transitions, direct billing, and folio posting."""
from rest_framework import status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response

from ..models import DiningTable, MenuItem
from ..permissions import IsDiningStaff
from ..selectors import (
    get_dining_tables_for_user,
    get_menu_items_for_user,
    get_dining_orders_for_user,
)
from ..serializers import (
    serialize_dining_table,
    serialize_menu_item,
    serialize_dining_order,
)
from ..services import (
    DiningTableService,
    MenuService,
    DiningOrderService,
    KitchenService,
)
from .helpers import _is_uuid, _require_org


class DiningTablesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def get(self, request, pk=None):
        qs = get_dining_tables_for_user(
            request.user,
            property_id=request.query_params.get("propertyId"),
            status_filter=request.query_params.get("status"),
        )
        if pk:
            table = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(table_number=pk).first()
            if not table:
                return Response({"error": "Table not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_dining_table(table))
        return Response([serialize_dining_table(t) for t in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        _, serialized = DiningTableService.create_table(org, request.user, request.data, request=request)
        return Response(serialized, status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = DiningTable.objects.for_user(request.user)
        table = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(table_number=pk).first()
        if not table:
            return Response({"error": "Table not found"}, status=status.HTTP_404_NOT_FOUND)
        _, serialized = DiningTableService.update_table(table, request.data)
        return Response(serialized)

    def put(self, request, pk=None):
        return self.patch(request, pk)

    def delete(self, request, pk=None):
        qs = DiningTable.objects.for_user(request.user)
        table = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(table_number=pk).first()
        if not table:
            return Response({"error": "Table not found"}, status=status.HTTP_404_NOT_FOUND)
        DiningTableService.delete_table(table)
        return Response({"message": f"Table {pk} removed successfully."}, status=status.HTTP_200_OK)


class MenuItemsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def get(self, request, pk=None):
        qs = get_menu_items_for_user(
            request.user,
            category=request.query_params.get("category"),
            station=request.query_params.get("station"),
            property_id=request.query_params.get("propertyId"),
            available_only=str(request.query_params.get("availableOnly", "")).lower() in ("1", "true"),
        )
        if pk:
            item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(code=pk).first()
            if not item:
                return Response({"error": "Item not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_menu_item(item))
        return Response([serialize_menu_item(i) for i in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        _, serialized = MenuService.create_menu_item(org, request.user, request.data, request=request)
        return Response(serialized, status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = MenuItem.objects.for_user(request.user)
        item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(code=pk).first()
        if not item:
            return Response({"error": "Item not found"}, status=status.HTTP_404_NOT_FOUND)
        _, serialized = MenuService.update_menu_item(item, request.data)
        return Response(serialized)

    def put(self, request, pk=None):
        return self.patch(request, pk)

    def delete(self, request, pk=None):
        qs = MenuItem.objects.for_user(request.user)
        item = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(code=pk).first()
        if not item:
            return Response({"error": "Item not found"}, status=status.HTTP_404_NOT_FOUND)
        item.delete()
        return Response({"message": f"Menu item {pk} deleted."}, status=status.HTTP_200_OK)


class DiningOrdersView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def get(self, request, pk=None):
        qs = get_dining_orders_for_user(
            request.user,
            status_filter=request.query_params.get("status"),
            table_id=request.query_params.get("tableId"),
            property_id=request.query_params.get("propertyId"),
        )
        if pk:
            order = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(order_number=pk).first()
            if not order:
                return Response({"error": "Dining order not found"}, status=status.HTTP_404_NOT_FOUND)
            return Response(serialize_dining_order(order))
        return Response([serialize_dining_order(o) for o in qs])

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        _, serialized = DiningOrderService.create_order(org, request.user, request.data, request=request)
        return Response(serialized, status=status.HTTP_201_CREATED)

    def patch(self, request, pk=None):
        qs = get_dining_orders_for_user(request.user)
        order = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(order_number=pk).first()
        if not order:
            return Response({"error": "Dining order not found"}, status=status.HTTP_404_NOT_FOUND)
        new_status = request.data.get("status")
        if not new_status:
            return Response({"error": "status is required."}, status=status.HTTP_400_BAD_REQUEST)
        _, serialized = DiningOrderService.transition_status(
            order,
            new_status=new_status,
            actor=request.user,
            reason=request.data.get("reason", ""),
        )
        return Response(serialized)


class DiningOrderStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def patch(self, request, pk=None):
        return DiningOrdersView().patch(request, pk=pk)

    def post(self, request, pk=None):
        return DiningOrdersView().patch(request, pk=pk)


class DiningOrderBillingView(APIView):
    """Direct restaurant POS payment settlement for walk-in / non-room dining checks."""
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def post(self, request, pk=None):
        qs = get_dining_orders_for_user(request.user)
        order = qs.filter(id=pk).first() if _is_uuid(pk) else qs.filter(order_number=pk).first()
        if not order:
            return Response({"error": "Dining order not found"}, status=status.HTTP_404_NOT_FOUND)
        _, serialized = DiningOrderService.bill_order_direct(
            order,
            payment_method=request.data.get("paymentMethod", "CASH"),
            tax_amount=request.data.get("taxAmount"),
            service_charge=request.data.get("serviceCharge"),
            discount_amount=request.data.get("discountAmount"),
            actor=request.user,
        )
        return Response({"success": True, "order": serialized}, status=status.HTTP_200_OK)


class DiningOrderKOTView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def post(self, request):
        org, err = _require_org(request)
        if err:
            return err
        _, serialized = KitchenService.create_kot(org, request.user, request.data, request=request)
        return Response(serialized, status=status.HTTP_201_CREATED)


class DiningOrderFolioView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def post(self, request, order_id=None):
        org, err = _require_org(request)
        if err:
            return err
        result = DiningOrderService.post_order_to_folio(
            org,
            request.user,
            request.data,
            order_id=order_id,
        )
        if result is None:
            room_ref = request.data.get("roomNumber") or request.data.get("folioId") or "target"
            return Response(
                {"success": False, "error": f"No open folio found for Room {room_ref}."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(result, status=status.HTTP_200_OK)


class PostOrderToRoomView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsDiningStaff]

    def post(self, request, order_id=None):
        return DiningOrderFolioView().post(request, order_id=order_id)
