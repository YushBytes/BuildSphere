"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import { AlertTriangle, Ban, CloudOff, Inbox, Lock, RefreshCw, ServerCrash } from "lucide-react";
import type { ReactNode } from "react";

import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";

import { Button } from "./primitives";

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("bs-skeleton h-4", className)} />;
}

export function LoadingBlock({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-live="polite" className="space-y-2.5">
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className={cn("h-4", i % 3 === 2 ? "w-2/3" : "w-full")} />
      ))}
    </div>
  );
}

export function EmptyState({ title, description, action, icon }: { title: string; description?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
      <div className="text-subtle">{icon ?? <Inbox className="size-6" aria-hidden />}</div>
      <p className="text-[13px] font-medium text-fg">{title}</p>
      {description && <p className="max-w-md text-xs text-muted">{description}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

const KIND_COPY: Record<string, { icon: ReactNode; title: string }> = {
  network: { icon: <CloudOff className="size-6" aria-hidden />, title: "Cannot reach BuildSphere" },
  timeout: { icon: <CloudOff className="size-6" aria-hidden />, title: "The request timed out" },
  unavailable: { icon: <CloudOff className="size-6" aria-hidden />, title: "The BuildSphere API is unavailable" },
  unauthenticated: { icon: <Lock className="size-6" aria-hidden />, title: "No identity" },
  forbidden: { icon: <Ban className="size-6" aria-hidden />, title: "Permission denied" },
  not_found: { icon: <Inbox className="size-6" aria-hidden />, title: "Not found" },
  server: { icon: <ServerCrash className="size-6" aria-hidden />, title: "The server could not complete the request" },
};

export function ErrorState({ error, onRetry, compact }: { error: unknown; onRetry?: () => void; compact?: boolean }) {
  const e = error instanceof ApiError ? error : new ApiError(0, "unexpected", error instanceof Error ? error.message : "Something went wrong.");
  const copy = KIND_COPY[e.kind] ?? { icon: <AlertTriangle className="size-6" aria-hidden />, title: "The request failed" };
  const retryable = ["network", "timeout", "unavailable", "server"].includes(e.kind);
  return (
    <div role="alert" className={cn("flex flex-col items-center gap-2 px-4 text-center", compact ? "py-4" : "py-10")}>
      <div className={e.kind === "forbidden" ? "text-warning" : "text-danger"}>{copy.icon}</div>
      <p className="text-[13px] font-medium text-fg">{copy.title}</p>
      <p className="max-w-lg text-xs text-muted">{e.detail}</p>
      <p className="font-mono text-[11px] text-subtle">
        {e.status ? `HTTP ${e.status} · ` : ""}
        {e.code}
      </p>
      {onRetry && retryable && (
        <Button size="sm" onClick={onRetry} className="mt-1">
          <RefreshCw className="size-3" aria-hidden /> Retry
        </Button>
      )}
    </div>
  );
}

/** Honest state for a capability the backend does not provide (never a fake feature). */
export function Unavailable({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-border-strong px-4 py-6 text-center">
      <p className="text-[13px] font-medium text-fg">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-lg text-xs text-muted">{children}</div>}
    </div>
  );
}

/**
 * Renders a query's loading / error / empty / data states consistently. `isEmpty` decides emptiness from the data;
 * refetch failures keep showing the last data with a stale warning instead of blanking the page.
 */
export function QueryState<T>({ query, children, isEmpty, empty, loading, compact }: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
  isEmpty?: (data: T) => boolean;
  empty?: ReactNode;
  loading?: ReactNode;
  compact?: boolean;
}) {
  if (query.isPending) return <>{loading ?? <LoadingBlock />}</>;
  if (query.isError && query.data === undefined) return <ErrorState error={query.error} onRetry={() => void query.refetch()} compact={compact} />;
  const data = query.data as T;
  if (isEmpty?.(data)) return <>{empty ?? <EmptyState title="Nothing here yet" />}</>;
  return (
    <>
      {query.isError && (
        <p role="status" className="mb-2 text-xs text-warning">Showing the last loaded data; refreshing failed.</p>
      )}
      {children(data)}
    </>
  );
}
