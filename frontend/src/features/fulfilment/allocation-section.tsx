import { useMemo, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { Panel, PanelBody, PanelHead } from "@/components/ui/panel";
import { StatusPill } from "@/components/ui/status-pill";
import { formatQuantity } from "@/features/inventory/format";
import { balancesQueryOptions } from "@/features/inventory/queries";
import {
  compareDecimalStrings,
  sumDecimalStrings,
} from "@/features/ledger/format";
import type { SalesOrderLineOut } from "@/features/sales/api";
import type {
  AllocationOut,
  AllocationRunOut,
  ShipmentListOut,
} from "./api";
import {
  ALLOCATABLE_STATUSES,
  allocationStateLabel,
  allocationStateTone,
  derivedLineAllocationState,
  lineOutstanding,
  lineShortfall,
} from "./constants";
import { apiErrorMessage } from "./errors";
import {
  allocateSalesOrderAndInvalidate,
  allocationsQueryOptions,
  createShipmentsAndInvalidate,
  releaseAllocationAndInvalidate,
  shipmentsForOrderQueryOptions,
} from "./queries";
import { t, tx } from "@/lib/labels";
import { sentenceCase } from "@/lib/wording";

export interface AllocationSectionProps {
  salesOrderId: string;
  status: number | null;
  lines?: SalesOrderLineOut[];
  canViewAllocations: boolean;
  canAllocate: boolean;
  canRelease: boolean;
  canCreateShipment: boolean;
  canViewShipments: boolean;
  /** Show on-hand / allocated / available stock figures per line. */
  showStockFigures?: boolean;
}

interface StockFigures {
  onHand: string;
  allocated: string;
  available: string;
}

function productSkuForLine(
  linesById: Map<string, SalesOrderLineOut>,
  allocation: AllocationOut,
): string {
  const line = linesById.get(allocation.sales_order_line_id);
  return line?.product_sku ?? "—";
}

function lotSerialLabel(allocation: AllocationOut): string {
  return allocation.serial_number ?? allocation.lot_number ?? "—";
}

/**
 * Allocations and linked shipments for one sales order (feature 16).
 * Shared by the allocations worklist detail and the sales-order
 * screen: per-line ordered / allocated / fulfilled / outstanding with
 * the derived allocation state and plain shortfalls, the allocation
 * rows themselves (location, lot/serial, stock quantity, state), a
 * re-run of allocation, release of active rows, and shipment creation
 * from the active allocations. Allocation is a reservation only —
 * never shown as a stock movement.
 */
export function AllocationSection({
  salesOrderId,
  status,
  lines,
  canViewAllocations,
  canAllocate,
  canRelease,
  canCreateShipment,
  canViewShipments,
  showStockFigures = false,
}: AllocationSectionProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [lastRun, setLastRun] = useState<AllocationRunOut | null>(null);
  const [allocateBusy, setAllocateBusy] = useState(false);
  const [allocateError, setAllocateError] = useState<string | null>(null);
  const [releaseTarget, setReleaseTarget] =
    useState<AllocationOut | null>(null);
  const [releaseBusy, setReleaseBusy] = useState(false);
  const [releaseError, setReleaseError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createdNumbers, setCreatedNumbers] = useState<
    Array<{ id: string; documentNumber: string }>
  >([]);

  const allocationsQuery = useQuery(
    allocationsQueryOptions(salesOrderId, canViewAllocations),
  );
  const shipmentsQuery = useQuery(
    shipmentsForOrderQueryOptions(salesOrderId, canViewShipments),
  );

  const stockPairs = useMemo(() => {
    if (!showStockFigures || !lines) {
      return [] as Array<{ key: string; productId: string; warehouseId: string }>;
    }
    const seen = new Map<string, { productId: string; warehouseId: string }>();
    for (const line of lines) {
      const warehouseId = line.warehouse_id;
      if (!warehouseId) continue;
      const key = `${line.product_id}|${warehouseId}`;
      if (!seen.has(key)) {
        seen.set(key, { productId: line.product_id, warehouseId });
      }
    }
    return [...seen.entries()].map(([key, pair]) => ({ key, ...pair }));
  }, [lines, showStockFigures]);

  const balanceQueries = useQueries({
    queries: stockPairs.map((pair) => ({
      ...balancesQueryOptions({
        productId: pair.productId,
        warehouseId: pair.warehouseId,
        pageSize: 100,
      }),
      retry: false,
    })),
  });

  const stockByPair = useMemo(() => {
    const figures = new Map<string, StockFigures>();
    stockPairs.forEach((pair, index) => {
      const rows = balanceQueries[index]?.data?.data ?? [];
      const scoped = rows.filter((row) => row.warehouse_id === pair.warehouseId);
      figures.set(pair.key, {
        onHand: sumDecimalStrings(scoped.map((row) => row.on_hand)),
        allocated: sumDecimalStrings(scoped.map((row) => row.allocated)),
        available: sumDecimalStrings(scoped.map((row) => row.available)),
      });
    });
    return figures;
  }, [balanceQueries, stockPairs]);

  const linesById = useMemo(
    () => new Map((lines ?? []).map((line) => [line.id, line])),
    [lines],
  );

  const allocations = useMemo(() => {
    const rows = [...(allocationsQuery.data?.data ?? [])];
    rows.sort((a, b) => {
      const lineA = a.line_number ?? 0;
      const lineB = b.line_number ?? 0;
      if (lineA !== lineB) return lineA - lineB;
      const loc = (a.location_code ?? "").localeCompare(b.location_code ?? "");
      if (loc !== 0) return loc;
      return lotSerialLabel(a).localeCompare(lotSerialLabel(b));
    });
    return rows;
  }, [allocationsQuery.data?.data]);

  const activeAllocations = useMemo(
    () => allocations.filter((row) => row.state === "ACTIVE"),
    [allocations],
  );

  const allocatable = status !== null && ALLOCATABLE_STATUSES.includes(status);
  const showAllocate = canAllocate && allocatable;
  const showCreateShipment = canCreateShipment && allocatable;

  const handleAllocate = async () => {
    if (allocateBusy) return;
    setAllocateBusy(true);
    setAllocateError(null);
    try {
      const run = await allocateSalesOrderAndInvalidate(
        queryClient,
        salesOrderId,
      );
      setLastRun(run);
    } catch (error) {
      setAllocateError(
        apiErrorMessage(error, t("fulfilment.the-allocation-could-not-be-run", "The allocation could not be run.")),
      );
    } finally {
      setAllocateBusy(false);
    }
  };

  const handleReleaseConfirm = async () => {
    if (!releaseTarget || releaseBusy) return;
    setReleaseBusy(true);
    setReleaseError(null);
    try {
      await releaseAllocationAndInvalidate(
        queryClient,
        releaseTarget.id,
        salesOrderId,
        null,
      );
      setReleaseTarget(null);
      setLastRun(null);
    } catch (error) {
      setReleaseError(
        apiErrorMessage(error, t("fulfilment.the-allocation-could-not-be-released", "The allocation could not be released.")),
      );
    } finally {
      setReleaseBusy(false);
    }
  };

  const handleCreateConfirm = async () => {
    if (createBusy) return;
    setCreateBusy(true);
    setCreateError(null);
    try {
      const created = await createShipmentsAndInvalidate(
        queryClient,
        salesOrderId,
      );
      setCreatedNumbers(
        created.data.map((shipment) => ({
          id: shipment.id,
          documentNumber: shipment.document_number,
        })),
      );
      setCreateOpen(false);
      if (created.data.length === 1) {
        void navigate({
          to: "/sales/shipments/$shipmentId",
          params: { shipmentId: created.data[0].id },
        });
      }
    } catch (error) {
      setCreateError(
        apiErrorMessage(error, t("fulfilment.the-shipment-could-not-be-created", "The shipment could not be created.")),
      );
    } finally {
      setCreateBusy(false);
    }
  };

  const lineColumns: DataTableColumn<SalesOrderLineOut>[] = [
    {
      key: "lineNumber",
      header: t("common.line", "Line"),
      render: (row) => String(row.line_number).padStart(2, "0"),
    },
    {
      key: "sku",
      header: t("common.sku", "SKU"),
      render: (row) => (
        <span>
          <span className="sku">{row.product_sku}</span>
          {showStockFigures ? (
            <span className="cell-sub" data-testid={`stock-figures-${row.id}`}>
              {" "}
              ·{" "}
              {(() => {
                const key = `${row.product_id}|${row.warehouse_id ?? ""}`;
                const figures = stockByPair.get(key);
                return figures
                  ? t(
                    "fulfilment.on-hand-on-hand-allocated-allocated-available-available",
                    "On hand {onHand} · Allocated {allocated} · Available {available}",
                    { onHand: formatQuantity(figures.onHand), allocated: formatQuantity(figures.allocated), available: formatQuantity(figures.available) },
                  )
                  : t("fulfilment.on-hand-allocated-available", "On hand — · Allocated — · Available —");
              })()}
            </span>
          ) : null}
        </span>
      ),
    },
    {
      key: "ordered",
      header: t("common.ordered", "Ordered"),
      numeric: true,
      render: (row) => formatQuantity(row.quantity),
    },
    {
      key: "allocated",
      header: t("common.allocated", "Allocated"),
      numeric: true,
      render: (row) => formatQuantity(row.quantity_allocated),
    },
    {
      key: "fulfilled",
      header: t("fulfilment.fulfilled", "Fulfilled"),
      numeric: true,
      render: (row) => formatQuantity(row.quantity_fulfilled),
    },
    {
      key: "outstanding",
      header: t("fulfilment.outstanding", "Outstanding"),
      numeric: true,
      render: (row) => formatQuantity(lineOutstanding(row)),
    },
    {
      key: "state",
      header: t("fulfilment.allocation-state", "Allocation state"),
      render: (row) => (
        <span className="cell-sub">
          {sentenceCase(derivedLineAllocationState(row).toUpperCase())}
        </span>
      ),
    },
    {
      key: "shortfall",
      header: t("fulfilment.shortfall", "Shortfall"),
      render: (row) => {
        const shortfall = lineShortfall(row);
        return compareDecimalStrings(shortfall, "0") > 0 ? (
          <span data-testid={`line-shortfall-${row.line_number}`}>
            {t("fulfilment.short-shortfall", "Short {shortfall}", { shortfall: formatQuantity(shortfall) })}
          </span>
        ) : (
          "—"
        );
      },
    },
  ];

  const allocationColumns: DataTableColumn<AllocationOut>[] = [
    {
      key: "lineNumber",
      header: t("common.line", "Line"),
      render: (row) =>
        row.line_number !== null
          ? String(row.line_number).padStart(2, "0")
          : "—",
    },
    {
      key: "sku",
      header: t("common.sku", "SKU"),
      render: (row) => (
        <span className="sku">{productSkuForLine(linesById, row)}</span>
      ),
    },
    {
      key: "location",
      header: t("common.location", "Location"),
      render: (row) => row.location_code ?? "—",
    },
    {
      key: "lotSerial",
      header: t("common.lot-serial", "Lot / serial"),
      render: (row) => lotSerialLabel(row),
    },
    {
      key: "quantity",
      header: t("fulfilment.qty-stock", "Qty (stock)"),
      numeric: true,
      render: (row) => formatQuantity(row.quantity),
    },
    {
      key: "lineState",
      header: t("fulfilment.line-state", "Line state"),
      render: (row) => (
        <span className="cell-sub">
          {row.line_allocation_state
            ? sentenceCase(row.line_allocation_state.toUpperCase())
            : "—"}
        </span>
      ),
    },
    {
      key: "state",
      header: t("fulfilment.state", "State"),
      render: (row) => (
        <StatusPill tone={allocationStateTone(row.state)}>
          {allocationStateLabel(row.state)}
        </StatusPill>
      ),
    },
    {
      key: "actions",
      header: t("common.actions", "Actions"),
      render: (row) =>
        canRelease && row.state === "ACTIVE" ? (
          <Button
            type="button"
            size="sm"
            aria-label={t(
              "fulfilment.release-allocation-on-line-line-number-at-location-code",
              "Release allocation on line {lineNumber} at {locationCode}",
              { lineNumber: row.line_number ?? "", locationCode: row.location_code ?? "" },
            )}
            onClick={() => {
              setReleaseError(null);
              setReleaseTarget(row);
            }}
          >
            {t("common.action-release", "Release")}
          </Button>
        ) : (
          "—"
        ),
    },
  ];

  const shipmentColumns: DataTableColumn<ShipmentListOut>[] = [
    {
      key: "documentNumber",
      header: t("fulfilment.shipment", "Shipment #"),
      render: (row) => <span className="sku">{row.document_number}</span>,
    },
    {
      key: "warehouse",
      header: t("common.warehouse", "Warehouse"),
      render: (row) => row.warehouse_code ?? "—",
    },
    {
      key: "status",
      header: t("common.status", "Status"),
      render: (row) => (
        <StatusPill tone={row.status === "DISPATCHED" ? "success" : "warning"}>
          {sentenceCase(row.status)}
        </StatusPill>
      ),
    },
    {
      key: "carrier",
      header: t("fulfilment.carrier-tracking", "Carrier / tracking"),
      render: (row) =>
        [row.carrier, row.tracking_number].filter(Boolean).join(" · ") || "—",
    },
    {
      key: "dispatchDate",
      header: t("fulfilment.dispatched", "Dispatched"),
      render: (row) => row.dispatch_date ?? "—",
    },
    {
      key: "invoiceable",
      header: t("fulfilment.invoiceable", "Invoiceable"),
      render: (row) => (
        <span data-testid={`so-shipment-invoiceable-${row.id}`}>
          {row.is_invoiceable ? t("common.yes", "Yes") : t("common.no", "No")}
        </span>
      ),
    },
    {
      key: "actions",
      header: t("common.actions", "Actions"),
      render: (row) => (
        <Link
          className="row-action"
          to="/sales/shipments/$shipmentId"
          params={{ shipmentId: row.id }}
          aria-label={t(
            "fulfilment.open-shipment-document-number",
            "Open shipment {documentNumber}",
            { documentNumber: row.document_number },
          )}
        >
          {t("common.open", "Open")}
        </Link>
      ),
    },
  ];

  if (!canViewAllocations && !canViewShipments && !lines) {
    return null;
  }

  return (
    <>
      <Panel aria-labelledby="fulfilment-allocations-title">
        <PanelHead
          title={t("common.allocations", "Allocations")}
          id="fulfilment-allocations-title"
          meta={
            canViewAllocations
              ? t(
                "fulfilment.active-allocations-active-reservation-only",
                "{activeAllocations} active · Reservation only",
                { activeAllocations: activeAllocations.length },
              )
              : t("fulfilment.reservation-only", "Reservation only")
          }
        />
        <PanelBody>
          <p className="cell-sub">
            {t(
              "fulfilment.allocation-is-a-reservation-only-no-stock",
              "Allocation is a reservation only — no stock movement. On hand, allocated and available are different figures and are shown separately.",
            )}
          </p>
          {lines && lines.length > 0 ? (
            <DataTable
              columns={lineColumns}
              rows={lines}
              getRowKey={(row) => row.id}
              caption={t(
                "fulfilment.sales-order-lines-with-ordered-allocated-fulfilled",
                "Sales order lines with ordered, allocated, fulfilled and outstanding quantities, derived allocation state and shortfall.",
              )}
              emptyTitle={t("common.no-lines", "No lines")}
              emptyMessage={t("fulfilment.this-order-has-no-lines", "This order has no lines.")}
            />
          ) : null}

          {lastRun ? (
            <div data-testid="allocation-run-results">
              <p className="cell-sub">
                {tx(
                  "fulfilment.value-shortfalls-never-block-outstanding-lines-stay",
                  "{value} — shortfalls never block; outstanding lines stay backordered.",
                  { value: <strong>{t("fulfilment.last-allocate-run", "Last allocate run")}</strong> },
                )}
              </p>
              <ul className="checks-list">
                {lastRun.results.map((result) => (
                  <li key={result.line_id}>
                    <span>
                      {t("fulfilment.line-value-requested-requested-quantity-allocated-allocated", "Line {value}: requested {requestedQuantity} · allocated {allocatedQuantity} · shortfall {shortfallQuantity}{shortfallQuantity2}", { value: String(result.line_number).padStart(2, "0"), requestedQuantity: formatQuantity(result.requested_quantity), allocatedQuantity: formatQuantity(result.allocated_quantity), shortfallQuantity: formatQuantity(result.shortfall_quantity), shortfallQuantity2: compareDecimalStrings(result.shortfall_quantity, "0") >
                      0
                        ? ` ${t(
                          "fulfilment.shortfall-shortfall-quantity-on-line-line-number",
                          "shortfall {shortfallQuantity} on line {lineNumber}",
                          { shortfallQuantity: formatQuantity(result.shortfall_quantity), lineNumber: result.line_number },
                        )}`
                        : "" })}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {allocateError ? (
            <div className="error-state" role="alert" data-testid="allocate-error">
              {allocateError}
            </div>
          ) : null}
          {createError ? (
            <div className="error-state" role="alert" data-testid="create-shipment-error">
              {createError}
            </div>
          ) : null}

          {createdNumbers.length > 0 ? (
            <div data-testid="created-shipments">
              <p className="cell-sub">
                <strong>{t("fulfilment.shipments-created", "Shipments created")}</strong>
              </p>
              <ul className="checks-list">
                {createdNumbers.map((shipment) => (
                  <li key={shipment.id}>
                    <Link
                      className="row-link"
                      to="/sales/shipments/$shipmentId"
                      params={{ shipmentId: shipment.id }}
                    >
                      {shipment.documentNumber}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="form-actions">
            {showAllocate ? (
              <Button
                type="button"
                variant="primary"
                disabled={allocateBusy}
                onClick={() => void handleAllocate()}
              >
                {allocateBusy ? t("common.action-allocating", "Allocating…") : t("fulfilment.action-allocate", "Allocate")}
              </Button>
            ) : null}
            {showCreateShipment ? (
              <Button
                type="button"
                disabled={createBusy}
                onClick={() => {
                  setCreateError(null);
                  setCreateOpen(true);
                }}
              >
                {t("fulfilment.create-shipment", "Create shipment")}
              </Button>
            ) : null}
          </div>

          {canViewAllocations ? (
            allocationsQuery.isPending ? (
              <div className="empty-state">
                <strong>{t("fulfilment.loading-allocations", "Loading allocations")}</strong>
                {t("fulfilment.reading-reservations-for-this-order", "Reading reservations for this order.")}
              </div>
            ) : allocationsQuery.isError ? (
              <div className="error-state" role="alert">
                {" "}
                {apiErrorMessage(
                  allocationsQuery.error,
                  t("fulfilment.the-allocations-could-not-be-loaded", "The allocations could not be loaded."),
                )}
              </div>
            ) : (
              <DataTable
                columns={allocationColumns}
                rows={allocations}
                getRowKey={(row) => row.id}
                caption={t(
                  "fulfilment.allocation-reservations-with-line-sku-location-lot",
                  "Allocation reservations with line, SKU, location, lot or serial, stock quantity and state.",
                )}
                emptyTitle={t("common.no-allocations", "No allocations")}
                emptyMessage={t(
                  "fulfilment.no-stock-has-been-reserved-for-this",
                  "No stock has been reserved for this order yet. Run allocation to reserve outstanding lines.",
                )}
              />
            )
          ) : (
            <p className="cell-sub">
              {t(
                "fulfilment.allocation-rows-need-sales-allocation-view",
                "Allocation rows need sales:allocation:view.",
              )}
            </p>
          )}
        </PanelBody>
      </Panel>

      {canViewShipments ? (
        <Panel aria-labelledby="fulfilment-shipments-title">
          <PanelHead
            title={t("common.shipments", "Shipments")}
            id="fulfilment-shipments-title"
            meta={t("fulfilment.one-per-warehouse", "One per warehouse")}
          />
          <PanelBody>
            {shipmentsQuery.isPending ? (
              <div className="empty-state">
                <strong>{t("fulfilment.loading-shipments", "Loading shipments")}</strong>
                {t("fulfilment.reading-shipments-for-this-order", "Reading shipments for this order.")}
              </div>
            ) : shipmentsQuery.isError ? (
              <div className="error-state" role="alert">
                {" "}
                {apiErrorMessage(
                  shipmentsQuery.error,
                  t("fulfilment.the-shipments-could-not-be-loaded", "The shipments could not be loaded."),
                )}
              </div>
            ) : (
              <DataTable
                columns={shipmentColumns}
                rows={shipmentsQuery.data?.data ?? []}
                getRowKey={(row) => row.id}
                caption={t(
                  "fulfilment.shipments-raised-from-this-sales-order-with",
                  "Shipments raised from this sales order with warehouse, status, carrier, tracking, dispatch date and invoiceable state.",
                )}
                emptyTitle={t("fulfilment.no-shipments", "No shipments")}
                emptyMessage={t(
                  "fulfilment.no-shipment-has-been-created-from-these",
                  "No shipment has been created from these allocations yet.",
                )}
              />
            )}
          </PanelBody>
        </Panel>
      ) : null}

      <ConfirmDialog
        open={releaseTarget !== null}
        title={t("fulfilment.release-allocation", "Release allocation")}
        description={
          releaseTarget
            ? t(
              "fulfilment.release-quantity-from-location-code-line-number-the-quantity",
              "Release {quantity} from {locationCode}{lineNumber}? The quantity returns to available stock. This is not a stock movement.",
              { quantity: formatQuantity(releaseTarget.quantity), locationCode: releaseTarget.location_code ?? t("fulfilment.this-location", "this location"), lineNumber: releaseTarget.line_number !== null ? ` · ${t("fulfilment.line-line-number", "Line {lineNumber}", { lineNumber: releaseTarget.line_number })}` : "" },
            )
            : undefined
        }
        confirmLabel={t("common.action-release", "Release")}
        busyLabel={t("common.action-releasing", "Releasing…")}
        busy={releaseBusy}
        error={releaseError}
        onConfirm={() => void handleReleaseConfirm()}
        onClose={() => {
          if (!releaseBusy) {
            setReleaseTarget(null);
            setReleaseError(null);
          }
        }}
      />

      <ConfirmDialog
        open={createOpen}
        title={t("fulfilment.create-shipment", "Create shipment")}
        description={t(
          "fulfilment.create-one-packed-shipment-per-warehouse-from",
          "Create one packed shipment per warehouse from the active allocations on this order ({activeAllocations} active allocations). Picking and packing happen on each shipment.",
          { activeAllocations: activeAllocations.length },
        )}
        confirmLabel={t("fulfilment.create-shipment", "Create shipment")}
        busyLabel={t("common.action-creating", "Creating…")}
        busy={createBusy}
        error={createError}
        onConfirm={() => void handleCreateConfirm()}
        onClose={() => {
          if (!createBusy) {
            setCreateOpen(false);
            setCreateError(null);
          }
        }}
      />
    </>
  );
}
