# Inventory & Procurement Architecture (Segment 10D)

## Existing Implemented Functionality

- **Models (`apps/operations/models/inventory.py`)**:
  - `StockCategory`, `StockItem` (with DB check constraints `stock_item_nonneg_stock` & `stock_item_nonneg_reorder`, and computed `sync_status()` thresholds: `out_of_stock` <= 0, `reorder_required` <= 50% reorder point, `low_stock` <= reorder point, `optimal` > reorder point).
  - `StockMovement` (auditable `IN` / `OUT` / `ADJUSTMENT` ledger with per-organization unique `idempotency_key` constraint `unique_stock_movement_idempotency`).
  - `PurchaseOrder` & `PurchaseOrderItem` (`draft -> dispatched -> delivered -> received` or `cancelled`, supporting multi-line PO items, `supplier_name`, `supplier_contact`, `received_at`, and `received_by`).
- **Services (`apps/operations/services/inventory.py`)**:
  - `InventoryService.create_item`, `InventoryService.adjust_stock` (row-locked `select_for_update()` + atomic conditional SQL `F('current_stock')` updates preventing negative stock and duplicate adjustments via `idempotency_key`), and `InventoryService.consume_stock` for controlled departmental consumption.
  - `ProcurementService.create_purchase_order` (validating same-property `StockItem` membership), `ProcurementService.transition_po_status`, and `ProcurementService.receive_purchase_order` (atomically incrementing stock sorted deterministically by `stock_item_id`, rejecting double-receipts, and logging idempotent `'IN'` `StockMovement` entries).
- **Endpoints (`apps/operations/urls.py`)**:
  - `/api/v1/inventory/stock/`, `/api/v1/inventory/stock/<pk>/`, `/api/v1/inventory/stock/<pk>/consume/`, `/api/v1/inventory/movements/`, `/api/v1/inventory/po/`, `/api/v1/inventory/po/<pk>/`, `/api/v1/inventory/po/<pk>/receive/`.
- **Real-time Operational Events**:
  - `INVENTORY_STOCK_ADJUSTED`, `INVENTORY_LOW_STOCK`, `PURCHASE_ORDER_CREATED`, and `PURCHASE_ORDER_RECEIVED` emitted on `channel='inventory'` scoped by property.

---

## Integration Evaluation: Consuming Departments

### Existing Integration
- **Direct Departmental Consumption (`InventoryService.consume_stock` / `POST /api/v1/inventory/stock/<pk>/consume/`)**:
  - Authorized department staff (`RESTAURANT_POS`, `CHEF_KITCHEN`, `HOUSEKEEPING`, `MAINTENANCE`) have `read_roles` across inventory views and `'consume'` action permission to deduct stock quantities atomically with a `department`, `reference`, and `idempotencyKey`.

### Proposed Future Enhancements (Requires Explicit Segment Approval)
1. **Menu Recipe / Bill-of-Materials (BOM) Auto-Deduction**: Mapping `MenuItem` -> ingredient `StockItem` ratios so `KOTOrder` firing automatically triggers `InventoryService.consume_stock(..., department='dining')`.
2. **Housekeeping Amenity Kits**: Mapping `HousekeepingTaskType` -> consumable linen/amenity SKUs for post-turnover replenishment tracking.
3. **Supplier Catalog & Accounts Payable Sync**: Dedicated `Supplier` vendor master model and GL accrual export integration in `apps/billing/` (not currently implemented to avoid unapproved accounting assumptions).
