"use client";

import { type ReactNode, useEffect, useId, useRef, useState } from "react";

import { ApiError } from "@/lib/api/client";

import { Button } from "./primitives";

/**
 * Confirmation dialog for consequential actions (approvals, cancellations, rollbacks). Uses the native modal <dialog>
 * (focus trapping, Escape to close, inert background). The confirm button stays disabled until `canConfirm`; the
 * dialog stays open and shows the backend's error if the action fails — nothing is marked successful locally.
 */
export function ConfirmDialog({ open, onClose, title, children, confirmLabel, tone = "primary", canConfirm = true, onConfirm }: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  tone?: "primary" | "danger";
  canConfirm?: boolean;
  onConfirm: () => Promise<unknown>;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      setError(null);
      if (typeof d.showModal === "function") d.showModal();
      else d.setAttribute("open", "");
    } else if (!open && d.open) {
      if (typeof d.close === "function") d.close();
      else d.removeAttribute("open");
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onClose();
      }}
      className="m-auto w-[min(640px,calc(100vw-2rem))] rounded-lg border border-border-strong bg-surface p-0 text-fg shadow-2xl"
    >
      {open && (
        <div className="flex max-h-[85vh] flex-col">
          <header className="border-b border-border px-5 py-3">
            <h2 id={titleId} className="text-[15px] font-semibold">{title}</h2>
          </header>
          <div className="space-y-3 overflow-y-auto px-5 py-4 text-[13px]">{children}</div>
          {error && (
            <div role="alert" className="mx-5 mb-3 rounded-md border border-danger/40 bg-danger-bg px-3 py-2 text-xs text-danger">
              <span className="font-medium">The backend refused this action:</span> {error.detail}
              <span className="ml-1 font-mono text-[11px] opacity-80">({error.code})</span>
            </div>
          )}
          <footer className="flex justify-end gap-2 border-t border-border px-5 py-3">
            <Button onClick={onClose} disabled={busy}>Cancel</Button>
            <Button
              variant={tone === "danger" ? "danger" : "primary"}
              disabled={!canConfirm || busy}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  await onConfirm();
                  onClose();
                } catch (e) {
                  setError(e instanceof ApiError ? e : new ApiError(0, "unexpected", e instanceof Error ? e.message : "The action failed."));
                } finally {
                  setBusy(false);
                }
              }}
            >
              {busy ? "Submitting…" : confirmLabel}
            </Button>
          </footer>
        </div>
      )}
    </dialog>
  );
}
