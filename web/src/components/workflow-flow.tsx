"use client";

import { useState } from "react";
import type { RunDetail, TaskSummary } from "@/lib/api/types";
import { Button, Notice, StatusBadge } from "@/components/ui/primitives";

/** Place recorded prerequisites before dependants. Independent tasks share a column. */
function arrange(tasks: TaskSummary[], edges: NonNullable<RunDetail["dependencies"]>) {
  const remaining = new Map(tasks.map(t => [t.key, t]));
  const placed = new Set<string>();
  const columns: TaskSummary[][] = [];
  while (remaining.size) {
    const ready = [...remaining.values()].filter(t => edges.every(e => e.target !== t.key || placed.has(e.source)));
    if (!ready.length) return { columns: [...columns, [...remaining.values()]], invalid: true };
    columns.push(ready);
    for (const t of ready) { remaining.delete(t.key); placed.add(t.key); }
  }
  return { columns, invalid: false };
}

export function WorkflowFlow({ run, onSelect }: { run: RunDetail; onSelect: (task: TaskSummary) => void }) {
  const [selectedKey, select] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  if (!run.tasks.length) return <p className="text-sm text-muted">No tasks have been recorded.</p>;
  if (!run.dependencies) return <Notice tone="info">Dependency data is unavailable for this run. The task table below still shows recorded status.</Notice>;
  if (run.tasks.length > 100) return <Notice tone="info">This run has {run.tasks.length} tasks. Use the task table to inspect this large execution.</Notice>;
  const { columns, invalid } = arrange(run.tasks, run.dependencies);
  const positions = new Map(columns.flatMap((column, x) => column.map((t, y) => [t.key, { x: x * 252 + 16, y: y * 112 + 16 }] as const)));
  const width = Math.max(280, columns.length * 252 + 16);
  const height = Math.max(160, Math.max(...columns.map(c => c.length)) * 112 + 16);
  const selected = run.tasks.find(t => t.key === selectedKey);
  const incoming = run.dependencies.filter(e => e.target === selectedKey);
  const outgoing = run.dependencies.filter(e => e.source === selectedKey);
  return <div className="space-y-3">
    <div className="flex flex-wrap items-center gap-2">
      <p className="mr-auto text-xs text-muted">Recorded prerequisites → dependent tasks. Select a task to inspect attempts and evidence.</p>
      <Button size="sm" aria-label="Zoom out execution flow" disabled={zoom <= .6} onClick={() => setZoom(z => Math.max(.6, z - .2))}>−</Button>
      <span className="tabular text-xs">{Math.round(zoom * 100)}%</span>
      <Button size="sm" aria-label="Zoom in execution flow" disabled={zoom >= 1.4} onClick={() => setZoom(z => Math.min(1.4, z + .2))}>+</Button>
      <Button size="sm" onClick={() => setZoom(1)}>Reset view</Button>
    </div>
    {invalid && <Notice tone="warning">Some recorded dependencies could not be ordered. Inspect their prerequisites before continuing.</Notice>}
    <div className="max-h-[540px] overflow-auto rounded-lg border border-border bg-surface-2" role="region" aria-label="Execution dependency map" tabIndex={0}>
      <div style={{ width: width * zoom, height: height * zoom }}>
        <div className="relative origin-top-left" style={{ width, height, transform: `scale(${zoom})` }}>
          <svg width={width} height={height} className="pointer-events-none absolute inset-0" aria-hidden="true">
            {run.dependencies.map((e, i) => {
              const from = positions.get(e.source), to = positions.get(e.target);
              if (!from || !to) return null;
              const active = selectedKey === e.source || selectedKey === e.target;
              const x1 = from.x + 216, y1 = from.y + 44, x2 = to.x, y2 = to.y + 44;
              return <path key={i} d={`M${x1},${y1} C${x1+18},${y1} ${x2-18},${y2} ${x2},${y2}`} fill="none" stroke={active ? "var(--accent)" : "var(--border-strong)"} strokeWidth={active ? 3 : 2} />;
            })}
          </svg>
          {run.tasks.map(t => {
            const p = positions.get(t.key)!;
            return <button key={t.id} type="button" aria-pressed={selectedKey === t.key} onClick={() => { select(t.key); onSelect(t); }}
              className={`absolute h-[88px] w-[216px] rounded-lg border bg-surface p-3 text-left shadow-sm transition-colors hover:border-accent focus-visible:outline-2 focus-visible:outline-accent ${selectedKey === t.key ? "border-accent" : "border-border-strong"}`}
              style={{left:p.x,top:p.y}}>
              <span className="block truncate text-sm font-semibold" title={t.key}>{t.key}</span>
              <span className="mt-2 flex items-center justify-between gap-1"><StatusBadge status={t.status} /><span className="tabular text-xs text-muted">{t.attempt_count}/{t.max_attempts} attempts</span></span>
            </button>;
          })}
        </div>
      </div>
    </div>
    {selected && <div className="space-y-1 text-sm" aria-live="polite">
      <p className="font-semibold">{selected.key}</p>
      <p className="text-muted">{incoming.length ? `Requires: ${incoming.map(e => `${e.source} (${e.condition})`).join(", ")}.` : "No prerequisites."}</p>
      <p className="text-muted">{outgoing.length ? `Enables: ${outgoing.map(e => `${e.target} (${e.condition})`).join(", ")}.` : "No dependent tasks."}</p>
    </div>}
  </div>;
}
