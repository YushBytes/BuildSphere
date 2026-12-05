"use client";

import Link from "next/link";
import { type ReactNode, useMemo, useState } from "react";

import { cn } from "@/lib/utils";

import { Button } from "./primitives";

export interface Column<T> {
  key: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  className?: string;
  /** Hidden below this breakpoint to keep tables usable on small screens. */
  hideBelow?: "sm" | "md" | "lg";
}

const HIDE: Record<string, string> = { sm: "hidden sm:table-cell", md: "hidden md:table-cell", lg: "hidden lg:table-cell" };

/** Accessible data table with optional client-side paging (for endpoints that return complete lists). */
export function DataTable<T>({ rows, columns, caption, rowKey, rowHref, pageSize, empty }: {
  rows: T[];
  columns: Column<T>[];
  caption: string;
  rowKey: (row: T) => string;
  rowHref?: (row: T) => string;
  pageSize?: number;
  empty?: ReactNode;
}) {
  const [page, setPage] = useState(0);
  const pages = pageSize ? Math.max(1, Math.ceil(rows.length / pageSize)) : 1;
  const visible = useMemo(() => (pageSize ? rows.slice(page * pageSize, page * pageSize + pageSize) : rows), [rows, page, pageSize]);
  if (!rows.length && empty) return <>{empty}</>;
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[13px]">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="border-b border-border text-left">
              {columns.map((c) => (
                <th key={c.key} scope="col" className={cn("px-3 py-2 text-[11px] font-medium uppercase tracking-wide text-subtle", c.hideBelow && HIDE[c.hideBelow], c.className)}>
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => (
              <tr key={rowKey(row)} className="border-b border-border/70 last:border-0 hover:bg-surface-2/60">
                {columns.map((c, i) => (
                  <td key={c.key} className={cn("px-3 py-2 align-top", c.hideBelow && HIDE[c.hideBelow], c.className)}>
                    {i === 0 && rowHref ? (
                      <Link href={rowHref(row)} className="font-medium text-fg hover:text-accent">
                        {c.cell(row)}
                      </Link>
                    ) : (
                      c.cell(row)
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pageSize && pages > 1 && (
        <nav aria-label={`${caption} pages`} className="flex items-center justify-between border-t border-border px-3 py-2 text-xs text-muted">
          <span className="tabular">
            {page * pageSize + 1}–{Math.min(rows.length, (page + 1) * pageSize)} of {rows.length}
          </span>
          <div className="flex gap-1">
            <Button size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
              Previous
            </Button>
            <Button size="sm" disabled={page >= pages - 1} onClick={() => setPage((p) => p + 1)}>
              Next
            </Button>
          </div>
        </nav>
      )}
    </div>
  );
}

/** Server-paged controls for endpoints with limit/offset. */
export function Pager({ total, limit, offset, onChange, label }: { total: number; limit: number; offset: number; onChange: (offset: number) => void; label: string }) {
  if (total <= limit) return null;
  return (
    <nav aria-label={`${label} pages`} className="flex items-center justify-between border-t border-border px-3 py-2 text-xs text-muted">
      <span className="tabular">
        {offset + 1}–{Math.min(total, offset + limit)} of {total}
      </span>
      <div className="flex gap-1">
        <Button size="sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>Previous</Button>
        <Button size="sm" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>Next</Button>
      </div>
    </nav>
  );
}

export interface TabDef {
  id: string;
  label: ReactNode;
  count?: number;
}

/** Accessible tabs (roving focus with arrow keys). */
export function Tabs({ tabs, value, onChange, label }: { tabs: TabDef[]; value: string; onChange: (id: string) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto border-b border-border">
      {tabs.map((t, i) => {
        const selected = t.id === value;
        return (
          <button
            key={t.id}
            role="tab"
            id={`tab-${t.id}`}
            aria-selected={selected}
            aria-controls={`panel-${t.id}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(t.id)}
            onKeyDown={(e) => {
              if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
              const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
              if (next) {
                onChange(next.id);
                document.getElementById(`tab-${next.id}`)?.focus();
              }
            }}
            className={cn(
              "-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-[13px] transition-colors",
              selected ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg",
            )}
          >
            {t.label}
            {t.count !== undefined && <span className="tabular ml-1.5 rounded bg-surface-3 px-1 text-[11px] text-muted">{t.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

export function TabPanel({ id, children }: { id: string; children: ReactNode }) {
  return (
    <div role="tabpanel" id={`panel-${id}`} aria-labelledby={`tab-${id}`} className="pt-4">
      {children}
    </div>
  );
}
