"use client";

import {
  ColumnDef,
  VisibilityState,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type Row,
  type SortingState,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ChevronDown, ChevronUp, ChevronsUpDown, Columns3 } from "lucide-react";
import { useMemo, useRef, useState } from "react";

import { Button } from "./Button";
import { cn } from "../../lib/cn";

interface DataTableProps<T> {
  columns: ColumnDef<T>[];
  data: T[];
  isLoading?: boolean;
  onRowClick?: (row: T) => void;
  enableSearch?: boolean;
  enableColumnVisibility?: boolean;
  enablePagination?: boolean;
  initialPageSize?: number;
  pageSizeOptions?: number[];
  theme?: "light" | "dark";
  searchPlaceholder?: string;
  tableMaxHeight?: string;
}

export default function DataTable<T>({
  columns,
  data,
  isLoading,
  onRowClick,
  enableSearch = true,
  enableColumnVisibility = true,
  enablePagination = true,
  initialPageSize = 20,
  pageSizeOptions = [20, 50, 100],
  theme = "light",
  searchPlaceholder = "Tìm kiếm...",
  tableMaxHeight,
}: DataTableProps<T>) {
  const [sorting, setSorting] = useState<SortingState>([]);
  const [globalFilter, setGlobalFilter] = useState("");
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>({});
  const [showColumns, setShowColumns] = useState(false);
  const scrollParentRef = useRef<HTMLDivElement>(null);
  const dark = theme === "dark";

  const table = useReactTable({
    data,
    columns,
    state: { sorting, globalFilter, columnVisibility },
    onSortingChange: setSorting,
    onGlobalFilterChange: setGlobalFilter,
    onColumnVisibilityChange: setColumnVisibility,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    ...(enablePagination ? { getPaginationRowModel: getPaginationRowModel() } : {}),
    globalFilterFn: "includesString",
    initialState: { pagination: { pageSize: initialPageSize } },
  });

  const rows = table.getRowModel().rows;
  const shouldVirtualize = Boolean(tableMaxHeight) && !isLoading && rows.length > 60;
  const rowVirtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollParentRef.current,
    estimateSize: () => 34,
    overscan: 8,
    enabled: shouldVirtualize,
  });
  const virtualRows = shouldVirtualize ? rowVirtualizer.getVirtualItems() : [];
  const topSpacer = shouldVirtualize ? virtualRows[0]?.start ?? 0 : 0;
  const bottomSpacer = shouldVirtualize
    ? Math.max(0, rowVirtualizer.getTotalSize() - (virtualRows[virtualRows.length - 1]?.end ?? 0))
    : 0;
  const rowsToRender: Row<T>[] = shouldVirtualize
    ? virtualRows.map((virtualRow) => rows[virtualRow.index]).filter((row): row is Row<T> => Boolean(row))
    : rows;
  const skeletonRows = useMemo(() => Array.from({ length: 8 }), []);
  const border = dark ? "border-cfo-border" : "border-fin-border";
  const tableBg = dark ? "bg-cfo-bg1" : "bg-fin-bg1";
  const headBg = dark ? "bg-cfo-bg0 text-cfo-text2" : "bg-fin-bg0 text-fin-text2";
  const rowHover = dark ? "hover:bg-cfo-bg2" : "hover:bg-fin-bg0";
  const text = dark ? "text-cfo-text1" : "text-fin-text1";

  return (
    <div className={cn("border rounded-lg overflow-hidden", tableBg, border)}>
      {(enableSearch || enableColumnVisibility) && (
        <div className={cn("px-3 py-2 border-b flex items-center gap-2", border)}>
          {enableSearch && (
            <input
              className={cn(
                "w-[220px] max-w-full rounded-md px-2.5 py-1 font-mono text-[11px] outline-none border",
                dark
                  ? "bg-cfo-bg0 border-cfo-border2 text-cfo-text0 placeholder:text-cfo-text2 focus:border-cfo-blue"
                  : "bg-fin-bg0 border-fin-border text-fin-text0 placeholder:text-fin-text3 focus:border-fin-green-md"
              )}
              placeholder={searchPlaceholder}
              value={globalFilter}
              onChange={(event) => setGlobalFilter(event.target.value)}
            />
          )}
          {enableColumnVisibility && (
            <div className="relative ml-auto">
              <Button
                type="button"
                theme={dark ? "dark" : "light"}
                variant="secondary"
                size="sm"
                onClick={() => setShowColumns((value) => !value)}
              >
                <Columns3 size={12} />
                Cột
              </Button>
              {showColumns && (
                <div
                  className={cn(
                    "absolute right-0 top-8 z-20 min-w-[160px] rounded border p-2 shadow-lg",
                    dark ? "bg-cfo-bg1 border-cfo-border text-cfo-text1" : "bg-white border-fin-border text-fin-text1"
                  )}
                >
                  {table
                    .getAllLeafColumns()
                    .filter((column) => column.getCanHide())
                    .map((column) => (
                      <label key={column.id} className="flex items-center gap-2 py-1 text-[10px]">
                        <input
                          type="checkbox"
                          checked={column.getIsVisible()}
                          onChange={column.getToggleVisibilityHandler()}
                        />
                        {column.id}
                      </label>
                    ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      <div ref={scrollParentRef} className="overflow-auto" style={tableMaxHeight ? { maxHeight: tableMaxHeight } : undefined}>
        <table className="w-full min-w-max border-collapse text-[11px]">
          <thead>
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id}>
                {headerGroup.headers.map((header) => (
                  <th key={header.id} className={cn("tbl-head sticky top-0 z-10", headBg)}>
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 disabled:cursor-default"
                      onClick={header.column.getToggleSortingHandler()}
                      disabled={!header.column.getCanSort()}
                    >
                      {flexRender(header.column.columnDef.header, header.getContext())}
                      {header.column.getIsSorted() === "asc" && <ChevronUp size={12} />}
                      {header.column.getIsSorted() === "desc" && <ChevronDown size={12} />}
                      {!header.column.getIsSorted() && header.column.getCanSort() && <ChevronsUpDown size={12} />}
                    </button>
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {isLoading ? (
              skeletonRows.map((_, rowIndex) => (
                <tr key={rowIndex} className={cn("border-b", border)}>
                  {columns.map((_, cellIndex) => (
                    <td key={cellIndex} className="tbl-cell">
                      <div className={cn("h-3 rounded animate-pulse", dark ? "bg-cfo-bg2" : "bg-fin-bg2")} />
                    </td>
                  ))}
                </tr>
              ))
            ) : rows.length ? (
              <>
                {shouldVirtualize && topSpacer > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={columns.length} style={{ height: topSpacer, padding: 0 }} />
                  </tr>
                )}
                {rowsToRender.map((row) => (
                  <tr
                    key={row.id}
                    onClick={() => onRowClick?.(row.original)}
                    className={cn("border-b last:border-b-0 min-h-[34px]", border, rowHover, onRowClick && "cursor-pointer")}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} className={cn("tbl-cell", text)}>
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
                {shouldVirtualize && bottomSpacer > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={columns.length} style={{ height: bottomSpacer, padding: 0 }} />
                  </tr>
                )}
              </>
            ) : (
              <tr>
                <td colSpan={columns.length} className={cn("tbl-cell text-center py-6", dark ? "text-cfo-text2" : "text-fin-text2")}>
                  Không có dữ liệu
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {enablePagination && (
        <div className={cn("px-3 py-2 border-t flex items-center gap-2 text-[10px]", border, dark ? "text-cfo-text2" : "text-fin-text2")}>
          <select
            value={table.getState().pagination.pageSize}
            onChange={(event) => table.setPageSize(Number(event.target.value))}
            className={cn(
              "rounded-sm border px-2 py-1 font-mono text-[10px]",
              dark ? "bg-cfo-bg0 border-cfo-border text-cfo-text1" : "bg-fin-bg0 border-fin-border text-fin-text1"
            )}
          >
            {pageSizeOptions.map((pageSize) => (
              <option key={pageSize} value={pageSize}>
                {pageSize}/trang
              </option>
            ))}
          </select>
          <div className="ml-auto flex items-center gap-2">
            <Button theme={dark ? "dark" : "light"} size="sm" variant="secondary" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>
              Trước
            </Button>
            <span className="tabular-nums">
              {table.getState().pagination.pageIndex + 1}/{table.getPageCount() || 1}
            </span>
            <Button theme={dark ? "dark" : "light"} size="sm" variant="secondary" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>
              Sau
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
