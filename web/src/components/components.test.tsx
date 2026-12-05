import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { AuditTable, summarizeMetadata } from "@/components/audit/audit-table";
import { DiffView } from "@/components/ui/code";
import { DataTable, Tabs } from "@/components/ui/data";
import { ConfirmDialog } from "@/components/ui/dialog";
import { StatusBadge } from "@/components/ui/primitives";
import { ErrorState, QueryState, Unavailable } from "@/components/ui/states";
import { ApiError } from "@/lib/api/client";
import type { AuditLog } from "@/lib/api/types";
import { GATE_OUTCOMES } from "@/lib/status";
import { fixture } from "@/test/utils";

beforeAll(() => {
  // jsdom has no modal dialog implementation.
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
});

describe("StatusBadge", () => {
  it("renders each gate outcome under its own name", () => {
    render(<div>{GATE_OUTCOMES.map((g) => <StatusBadge key={g} status={g} />)}</div>);
    for (const label of ["PASS", "FAIL", "BLOCKED", "INCOMPLETE", "Not applicable"]) expect(screen.getByText(label)).toBeInTheDocument();
  });
});

describe("ConfirmDialog", () => {
  function Harness({ onConfirm }: { onConfirm: () => Promise<unknown> }) {
    const [open, setOpen] = useState(true);
    const [checked, setChecked] = useState(false);
    return (
      <>
        <span data-testid="state">{open ? "open" : "closed"}</span>
        <ConfirmDialog open={open} onClose={() => setOpen(false)} title="Approve change set" confirmLabel="Approve" canConfirm={checked} onConfirm={onConfirm}>
          <label><input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} /> I reviewed it</label>
        </ConfirmDialog>
      </>
    );
  }

  it("stays disabled until confirmed, keeps the dialog open and shows the backend refusal", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn(async () => { throw new ApiError(409, "changeset_mismatch", "The hash does not match the exact change set awaiting approval."); });
    render(<Harness onConfirm={onConfirm} />);
    const approve = screen.getByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled();
    await user.click(screen.getByLabelText("I reviewed it"));
    await user.click(approve);
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("alert")).toHaveTextContent("changeset_mismatch");
    expect(screen.getByTestId("state")).toHaveTextContent("open");
  });

  it("closes only after the backend confirms", async () => {
    const user = userEvent.setup();
    let resolve: () => void = () => undefined;
    const onConfirm = vi.fn(() => new Promise<void>((r) => { resolve = r; }));
    render(<Harness onConfirm={onConfirm} />);
    await user.click(screen.getByLabelText("I reviewed it"));
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByRole("button", { name: "Submitting…" })).toBeDisabled();
    expect(screen.getByTestId("state")).toHaveTextContent("open");
    resolve();
    await waitFor(() => expect(screen.getByTestId("state")).toHaveTextContent("closed"));
  });
});

describe("QueryState and error states", () => {
  function Probe({ fn, empty }: { fn: () => Promise<number[]>; empty?: boolean }) {
    const q = useQuery({ queryKey: ["probe", String(fn)], queryFn: fn, retry: false });
    return <QueryState query={q} isEmpty={empty ? (d) => d.length === 0 : undefined} empty={<p>Nothing yet</p>}>{(d) => <p>items: {d.length}</p>}</QueryState>;
  }
  const wrap = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

  it("shows loading, then data", async () => {
    wrap(<Probe fn={async () => [1, 2]} />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    expect(await screen.findByText("items: 2")).toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    wrap(<Probe fn={async () => []} empty />);
    expect(await screen.findByText("Nothing yet")).toBeInTheDocument();
  });

  it("explains permission errors without a retry and network errors with one", async () => {
    wrap(<Probe fn={async () => { throw new ApiError(403, "forbidden", "User x needs the owner or admin role."); }} />);
    expect(await screen.findByText("Permission denied")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retry/i })).not.toBeInTheDocument();
    render(<ErrorState error={new ApiError(0, "network_error", "unreachable")} onRetry={() => undefined} />);
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("states unavailable capabilities honestly", () => {
    render(<Unavailable title="Notifications are not available">No notification service exists.</Unavailable>);
    expect(screen.getByText("Notifications are not available")).toBeInTheDocument();
  });
});

describe("tables, tabs and diffs", () => {
  it("pages long tables", async () => {
    const user = userEvent.setup();
    const rows = Array.from({ length: 30 }, (_, i) => ({ id: `r${i}` }));
    render(<DataTable caption="Rows" rows={rows} rowKey={(r) => r.id} pageSize={10} columns={[{ key: "id", header: "Id", cell: (r) => r.id }]} />);
    expect(screen.getByText("r0")).toBeInTheDocument();
    expect(screen.queryByText("r10")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("r10")).toBeInTheDocument();
    expect(screen.getByText("11–20 of 30")).toBeInTheDocument();
  });

  it("moves between tabs with the arrow keys", async () => {
    const user = userEvent.setup();
    function T() {
      const [v, setV] = useState("a");
      return <Tabs label="Sections" value={v} onChange={setV} tabs={[{ id: "a", label: "A" }, { id: "b", label: "B" }]} />;
    }
    render(<T />);
    screen.getByRole("tab", { name: "A" }).focus();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "B" })).toHaveAttribute("aria-selected", "true");
  });

  it("renders a real change-set diff with additions and removals", () => {
    const cs = fixture<{ diffs: Record<string, string> }>("delivery_changeset");
    const [path, diff] = Object.entries(cs.diffs)[0] as [string, string];
    render(<DiffView path={path} diff={diff} />);
    expect(screen.getByText(path)).toBeInTheDocument();
    expect(screen.getAllByText(/added:/).length).toBeGreaterThan(0);
  });
});

describe("audit history", () => {
  it("filters records and never shows sensitive metadata keys", async () => {
    const user = userEvent.setup();
    const logs = fixture<AuditLog[]>("project_audit_logs");
    expect(summarizeMetadata({ api_key: "x", token: "y", version: 2 })).toBe("version: 2");
    render(<AuditTable logs={logs} />);
    expect(screen.getByText(`${logs.length} of ${logs.length} records`)).toBeInTheDocument();
    const action = logs[0]?.action ?? "";
    await user.type(screen.getByPlaceholderText("e.g. delivery.case"), action);
    const matching = logs.filter((l) => l.action.includes(action)).length;
    expect(screen.getByText(`${matching} of ${logs.length} records`)).toBeInTheDocument();
  });
});
