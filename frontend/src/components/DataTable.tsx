import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { EmptyState, ErrorBanner, LoadingRows } from "./ui";

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right" | "center";
  minWidth?: number;
  width?: number | string;
  sortValue?: (row: T) => string | number | null | undefined;
  render: (row: T) => ReactNode;
  className?: string;
  headerClassName?: string;
}

export interface DataTableProps<T> {
  data: T[];
  columns: DataTableColumn<T>[];
  rowKey: (row: T, index: number) => string;
  searchPlaceholder?: string;
  searchText?: (row: T) => string;
  searchValue?: string;
  onSearchChange?: (val: string) => void;
  toolbarExtra?: ReactNode;
  pageSize?: number;
  pageSizeOptions?: number[];
  paginate?: boolean;
  defaultSortKey?: string;
  defaultSortDir?: "asc" | "desc";
  onRowClick?: (row: T) => void;
  selectedRowKey?: string | null;
  loading?: boolean;
  error?: string | null;
  emptyTitle?: string;
  emptyDescription?: string;
  dense?: boolean;
  ariaLabel?: string;
}

export function DataTable<T>({
  data,
  columns,
  rowKey,
  searchPlaceholder,
  searchText,
  searchValue,
  onSearchChange,
  toolbarExtra,
  pageSize: initialPageSize = 15,
  pageSizeOptions = [10, 15, 25, 50],
  paginate = true,
  defaultSortKey,
  defaultSortDir = "asc",
  onRowClick,
  selectedRowKey,
  loading = false,
  error = null,
  emptyTitle = "No matching records",
  emptyDescription = "Adjust filters or generate new activity to populate this view.",
  ariaLabel = "Operational data table",
}: DataTableProps<T>) {
  const [internalSearch, setInternalSearch] = useState("");
  const [sortKey, setSortKey] = useState<string | null>(defaultSortKey ?? null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">(defaultSortDir);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(initialPageSize);

  const effectiveSearch = searchValue !== undefined ? searchValue : internalSearch;
  const setSearch = (val: string) => {
    setPage(1);
    if (onSearchChange) onSearchChange(val);
    else setInternalSearch(val);
  };

  const filtered = useMemo(() => {
    const q = effectiveSearch.trim().toLowerCase();
    if (!q || !searchText) return data;
    return data.filter((row) => searchText(row).toLowerCase().includes(q));
  }, [data, effectiveSearch, searchText]);

  const sorted = useMemo(() => {
    if (!sortKey) return filtered;
    const col = columns.find((c) => c.key === sortKey);
    if (!col?.sortValue) return filtered;
    const copy = [...filtered];
    copy.sort((a, b) => {
      const va = col.sortValue!(a);
      const vb = col.sortValue!(b);
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      if (typeof va === "number" && typeof vb === "number") {
        return sortDir === "asc" ? va - vb : vb - va;
      }
      const cmp = String(va).localeCompare(String(vb), undefined, { numeric: true });
      return sortDir === "asc" ? cmp : -cmp;
    });
    return copy;
  }, [filtered, sortKey, sortDir, columns]);

  const totalPages = paginate ? Math.max(1, Math.ceil(sorted.length / pageSize)) : 1;
  const safePage = Math.min(page, totalPages);
  const visibleRows = paginate
    ? sorted.slice((safePage - 1) * pageSize, safePage * pageSize)
    : sorted;

  const toggleSort = (col: DataTableColumn<T>) => {
    if (!col.sortValue) return;
    if (sortKey !== col.key) {
      setSortKey(col.key);
      setSortDir("asc");
    } else if (sortDir === "asc") {
      setSortDir("desc");
    } else {
      setSortKey(null);
    }
    setPage(1);
  };

  const showToolbar = Boolean((searchText && searchPlaceholder) || toolbarExtra);
  const minTableWidth = columns.reduce((acc, c) => acc + (c.minWidth ?? 110), 0);

  if (error) {
    return <ErrorBanner message={error} />;
  }

  return (
    <div className="min-w-0 space-y-3">
      {showToolbar ? (
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          {searchText && searchPlaceholder ? (
            <div className="relative min-w-[210px] max-w-sm flex-1">
              <Search
                size={14}
                className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2"
                style={{ color: "var(--pt-text-muted)" }}
                aria-hidden="true"
              />
              <input
                type="search"
                value={effectiveSearch}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={searchPlaceholder}
                aria-label={searchPlaceholder}
                className="pt-input pl-8"
              />
            </div>
          ) : (
            <div />
          )}
          {toolbarExtra ? (
            <div className="flex flex-wrap items-center gap-2">{toolbarExtra}</div>
          ) : null}
        </div>
      ) : null}

      {loading && data.length === 0 ? (
        <LoadingRows rows={5} />
      ) : visibleRows.length === 0 ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div
          className="pt-scroll-x rounded border"
          style={{ borderColor: "var(--pt-border)", backgroundColor: "var(--pt-surface)" }}
        >
          <table
            className="pt-table"
            aria-label={ariaLabel}
            style={{ minWidth: minTableWidth > 0 ? `${minTableWidth}px` : undefined }}
          >
            <thead>
              <tr>
                {columns.map((col) => {
                  const sortable = Boolean(col.sortValue);
                  const active = sortKey === col.key;
                  const alignClass =
                    col.align === "right"
                      ? "text-right"
                      : col.align === "center"
                        ? "text-center"
                        : "text-left";
                  return (
                    <th
                      key={col.key}
                      scope="col"
                      aria-sort={
                        sortable
                          ? active
                            ? sortDir === "asc"
                              ? "ascending"
                              : "descending"
                            : "none"
                          : undefined
                      }
                      className={`${alignClass} ${col.headerClassName ?? ""}`}
                      style={{
                        minWidth: col.minWidth ? `${col.minWidth}px` : undefined,
                        width: col.width,
                      }}
                    >
                      {sortable ? (
                        <button
                          type="button"
                          onClick={() => toggleSort(col)}
                          className={`inline-flex cursor-pointer items-center gap-1 uppercase tracking-wider hover:opacity-100 ${
                            col.align === "right" ? "flex-row-reverse" : ""
                          }`}
                          style={{ color: active ? "var(--pt-accent)" : "inherit" }}
                        >
                          <span>{col.header}</span>
                          {active ? (
                            sortDir === "asc" ? (
                              <ArrowUp size={12} aria-hidden="true" />
                            ) : (
                              <ArrowDown size={12} aria-hidden="true" />
                            )
                          ) : (
                            <ArrowUpDown size={12} className="opacity-50" aria-hidden="true" />
                          )}
                        </button>
                      ) : (
                        col.header
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {visibleRows.map((row, idx) => {
                const key = rowKey(row, idx);
                const isSelected = selectedRowKey === key;
                return (
                  <tr
                    key={key}
                    onClick={onRowClick ? () => onRowClick(row) : undefined}
                    onKeyDown={
                      onRowClick
                        ? (e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              onRowClick(row);
                            }
                          }
                        : undefined
                    }
                    tabIndex={onRowClick ? 0 : undefined}
                    className={onRowClick ? "cursor-pointer" : ""}
                    style={
                      isSelected
                        ? { backgroundColor: "var(--pt-accent-soft)" }
                        : undefined
                    }
                  >
                    {columns.map((col) => {
                      const alignClass =
                        col.align === "right"
                          ? "text-right"
                          : col.align === "center"
                            ? "text-center"
                            : "text-left";
                      return (
                        <td
                          key={col.key}
                          className={`${alignClass} ${col.className ?? ""}`}
                          style={{
                            minWidth: col.minWidth ? `${col.minWidth}px` : undefined,
                          }}
                        >
                          {col.render(row)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {paginate && sorted.length > 0 ? (
        <div
          className="flex flex-wrap items-center justify-between gap-2 text-[12.5px]"
          style={{ color: "var(--pt-text-muted)" }}
        >
          <div className="font-mono tabular-nums">
            Showing {(safePage - 1) * pageSize + 1}–
            {Math.min(safePage * pageSize, sorted.length)} of {sorted.length} record
            {sorted.length === 1 ? "" : "s"}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5">
              <span>Rows:</span>
              <select
                aria-label="Rows per page"
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="pt-select w-auto py-1 text-[12.5px]"
              >
                {pageSizeOptions.map((sz) => (
                  <option key={sz} value={sz}>
                    {sz}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex items-center gap-1">
              <button
                type="button"
                className="pt-btn pt-btn-secondary pt-btn-sm"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                aria-label="Previous page"
              >
                <ChevronLeft size={14} /> Prev
              </button>
              <span className="px-2 font-mono tabular-nums">
                {safePage} / {totalPages}
              </span>
              <button
                type="button"
                className="pt-btn pt-btn-secondary pt-btn-sm"
                disabled={safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                aria-label="Next page"
              >
                Next <ChevronRight size={14} />
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
