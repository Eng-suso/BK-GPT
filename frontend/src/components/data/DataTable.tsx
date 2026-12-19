import { useMemo, type ReactNode } from "react";
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type OnChangeFn,
  type Row,
} from "@tanstack/react-table";
import { ChevronDown, ChevronsUpDown, ChevronUp } from "lucide-react";

import { cn } from "@/lib/utils";
import { Checkbox } from "@/ui/checkbox";
import { Skeleton } from "@/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/ui/table";

export type DataTableProps<T> = {
  columns: ColumnDef<T>[];
  data: T[];
  getRowId: (row: T) => string;
  onRowClick?: (row: T) => void;
  selectedRowId?: string | null;
  sorting?: SortingState;
  onSortingChange?: OnChangeFn<SortingState>;
  isLoading?: boolean;
  skeletonRows?: number;
  /** Rendered in place of the table body when data is empty and not loading. */
  emptyState?: ReactNode;
  /** Footer slot (pagination). */
  footer?: ReactNode;
  className?: string;
  /**
   * Multi-selection. When `onCheckedChange` is given a leading checkbox column
   * appears; the header box toggles the rows on screen, not the hidden pages.
   */
  checkedIds?: ReadonlySet<string>;
  onCheckedChange?: (next: Set<string>) => void;
  /** Accessible name of a row's checkbox, e.g. "Select Ciclo ordini". */
  checkLabel?: (row: T) => string;
  checkAllLabel?: string;
};

const SELECT_COLUMN_ID = "__select";

/** Keeps clicks and keys on a checkbox from activating the row under it. */
function stop(event: { stopPropagation: () => void }): void {
  event.stopPropagation();
}

export function DataTable<T>({
  columns,
  data,
  getRowId,
  onRowClick,
  selectedRowId,
  sorting,
  onSortingChange,
  isLoading = false,
  skeletonRows = 8,
  emptyState,
  footer,
  className,
  checkedIds,
  onCheckedChange,
  checkLabel,
  checkAllLabel,
}: DataTableProps<T>): React.JSX.Element {
  const allColumns = useMemo<ColumnDef<T>[]>(() => {
    if (!onCheckedChange) return columns;
    const checked = checkedIds ?? new Set<string>();
    const pageIds = data.map(getRowId);
    const onPage = pageIds.filter((id) => checked.has(id)).length;
    const select: ColumnDef<T> = {
      id: SELECT_COLUMN_ID,
      enableSorting: false,
      header: () => (
        <Checkbox
          aria-label={checkAllLabel}
          disabled={pageIds.length === 0}
          checked={onPage === 0 ? false : onPage === pageIds.length ? true : "indeterminate"}
          onCheckedChange={(value) => {
            const next = new Set(checked);
            for (const id of pageIds) {
              if (value === true) next.add(id);
              else next.delete(id);
            }
            onCheckedChange(next);
          }}
        />
      ),
      cell: ({ row }) => (
        <span className="flex">
          <Checkbox
            aria-label={checkLabel?.(row.original)}
            checked={checked.has(row.id)}
            onCheckedChange={(value) => {
              const next = new Set(checked);
              if (value === true) next.add(row.id);
              else next.delete(row.id);
              onCheckedChange(next);
            }}
          />
        </span>
      ),
    };
    return [select, ...columns];
  }, [columns, data, getRowId, checkedIds, onCheckedChange, checkLabel, checkAllLabel]);

  // TanStack Table is intentionally not React-Compiler memoizable; that is fine
  // here — the table instance is recreated each render by design.
  // eslint-disable-next-line react-hooks/incompatible-library
  const table = useReactTable({
    data,
    columns: allColumns,
    getRowId,
    state: sorting ? { sorting } : undefined,
    onSortingChange,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    manualPagination: true,
  });

  const colCount = allColumns.length;
  const showEmpty = !isLoading && data.length === 0 && emptyState;

  const skeletonBody = useMemo(
    () =>
      Array.from({ length: skeletonRows }, (_, i) => (
        <TableRow key={`sk-${i}`} className="border-border/60">
          {allColumns.map((_, c) => (
            <TableCell key={c} className="h-14 px-3">
              <Skeleton className="h-3 w-[60%]" />
            </TableCell>
          ))}
        </TableRow>
      )),
    [allColumns, skeletonRows],
  );

  return (
    <div
      className={cn(
        "ui-surface ui-surface-panel flex min-h-0 flex-initial flex-col overflow-hidden",
        className,
      )}
    >
      <div className="min-h-0 flex-1 overflow-auto">
        <Table>
          <TableHeader className="[&_tr]:border-border">
            {table.getHeaderGroups().map((hg) => (
              <TableRow key={hg.id} className="hover:bg-transparent">
                {hg.headers.map((header) => {
                  const canSort = header.column.getCanSort();
                  const sorted = header.column.getIsSorted();
                  return (
                    <TableHead
                      key={header.id}
                      aria-sort={
                        !canSort
                          ? undefined
                          : sorted === "asc"
                            ? "ascending"
                            : sorted === "desc"
                              ? "descending"
                              : "none"
                      }
                      className={cn(
                        "h-auto ui-surface-toolbar px-3 py-3 text-xs font-medium text-muted-foreground",
                        header.column.id === SELECT_COLUMN_ID && "w-10 pr-0",
                      )}
                    >
                      {canSort ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="-mx-1 inline-flex items-center gap-1 rounded-sm px-1 py-0.5 select-none hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
                        >
                          {flexRender(
                            header.column.columnDef.header,
                            header.getContext(),
                          )}
                          {sorted === "asc" ? (
                            <ChevronUp className="size-3 opacity-70" />
                          ) : sorted === "desc" ? (
                            <ChevronDown className="size-3 opacity-70" />
                          ) : (
                            <ChevronsUpDown className="size-3 opacity-40" />
                          )}
                        </button>
                      ) : (
                        <span className="inline-flex items-center gap-1">
                          {flexRender(
                            header.column.columnDef.header,
                            header.getContext(),
                          )}
                        </span>
                      )}
                    </TableHead>
                  );
                })}
              </TableRow>
            ))}
          </TableHeader>

          <TableBody>
            {isLoading ? (
              skeletonBody
            ) : showEmpty ? (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={colCount} className="p-0 whitespace-normal">
                  {/* Stays within the visible width when the columns scroll sideways. */}
                  <div className="sticky left-0 w-[var(--table-viewport,100%)] min-w-0">{emptyState}</div>
                </TableCell>
              </TableRow>
            ) : (
              table.getRowModel().rows.map((row: Row<T>) => {
                const isSelected = selectedRowId === row.id;
                const activate = onRowClick
                  ? () => onRowClick(row.original)
                  : undefined;
                return (
                  <TableRow
                    key={row.id}
                    data-state={isSelected ? "selected" : undefined}
                    onClick={activate}
                    onKeyDown={
                      activate
                        ? (e) => {
                            if (e.key === "Enter") {
                              e.preventDefault();
                              activate();
                            }
                          }
                        : undefined
                    }
                    tabIndex={activate ? 0 : undefined}
                    aria-current={isSelected ? true : undefined}
                    className={cn(
                      "relative border-border/60 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
                      onRowClick && "cursor-pointer",
                      isSelected
                        ? "bg-[var(--color-surface-selected)] hover:bg-[var(--color-surface-selected)]"
                        : "hover:bg-muted/40",
                    )}
                  >
                    {row.getVisibleCells().map((cell, ci) => (
                      <TableCell
                        key={cell.id}
                        // Il box di spunta occupa poco: un tocco accanto non deve aprire la riga.
                        onClick={cell.column.id === SELECT_COLUMN_ID ? stop : undefined}
                        onKeyDown={cell.column.id === SELECT_COLUMN_ID ? stop : undefined}
                        className={cn(
                          "h-14 px-3 text-body-sm text-muted-foreground",
                          cell.column.id === SELECT_COLUMN_ID && "w-10 pr-0",
                          ci === 0 &&
                            isSelected &&
                            "before:absolute before:inset-y-0 before:left-0 before:w-[3px] before:bg-primary before:content-['']",
                        )}
                      >
                        {flexRender(
                          cell.column.columnDef.cell,
                          cell.getContext(),
                        )}
                      </TableCell>
                    ))}
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </div>

      {footer && (
        <div className="flex items-center justify-between border-t border-border ui-surface-toolbar px-4 py-3 text-xs text-muted-foreground">
          {footer}
        </div>
      )}
    </div>
  );
}
