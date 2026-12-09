"use client";

import { Minus, Plus, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";

import { Button } from "@/components/ui/primitives";
import type { GraphEdge, GraphNode } from "@/lib/api/types";
import { layoutGraph } from "@/lib/graph-layout";

const KIND_COLOR: Record<string, string> = {
  repository: "var(--accent)",
  directory: "var(--neutral)",
  component: "var(--incomplete)",
  file: "var(--info)",
  module: "var(--info)",
  class: "var(--success)",
  function: "var(--success)",
  endpoint: "var(--warning)",
  table: "var(--danger)",
  dependency: "var(--muted)",
};

/**
 * SVG rendering of the real X-Ray graph. Nodes are focusable buttons (keyboard: Tab, Enter); zoom with the controls or
 * the mouse wheel, pan by dragging. Loaded lazily by the X-Ray page so it never weighs down other routes.
 */
export default function GraphCanvas({ nodes, edges, selected, onSelect }: { nodes: GraphNode[]; edges: GraphEdge[]; selected: string | null; onSelect: (id: string) => void }) {
  const layout = useMemo(() => layoutGraph(nodes, edges), [nodes, edges]);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [drag, setDrag] = useState<{ x: number; y: number } | null>(null);
  const neighbours = useMemo(() => {
    if (!selected) return new Set<string>();
    const s = new Set<string>();
    for (const e of edges) {
      if (e.source === selected) s.add(e.target);
      if (e.target === selected) s.add(e.source);
    }
    return s;
  }, [edges, selected]);
  const vbW = layout.width / zoom;
  const vbH = layout.height / zoom;
  return (
    <div className="relative overflow-hidden rounded-md border border-border bg-code">
      <div className="absolute right-2 top-2 z-10 flex gap-1">
        <Button size="sm" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(4, z * 1.25))}><Plus className="size-3.5" aria-hidden /></Button>
        <Button size="sm" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.25, z / 1.25))}><Minus className="size-3.5" aria-hidden /></Button>
        <Button size="sm" aria-label="Reset view" onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }); }}><RotateCcw className="size-3.5" aria-hidden /></Button>
      </div>
      <svg
        role="group"
        aria-label={`Project graph: ${nodes.length} nodes, ${layout.edges.length} relationships`}
        className="h-[560px] w-full cursor-grab touch-none active:cursor-grabbing"
        viewBox={`${pan.x} ${pan.y} ${vbW} ${vbH}`}
        onWheel={(e) => setZoom((z) => Math.min(4, Math.max(0.25, z * (e.deltaY < 0 ? 1.1 : 0.9))))}
        onPointerDown={(e) => setDrag({ x: e.clientX, y: e.clientY })}
        onPointerUp={() => setDrag(null)}
        onPointerLeave={() => setDrag(null)}
        onPointerMove={(e) => {
          if (!drag) return;
          setPan((p) => ({ x: p.x - (e.clientX - drag.x) / zoom, y: p.y - (e.clientY - drag.y) / zoom }));
          setDrag({ x: e.clientX, y: e.clientY });
        }}
      >
        {layout.columns.map((c) => (
          <text key={c.kind} x={c.x} y={28} fill="var(--subtle)" fontSize={11} fontFamily="var(--font-mono)">
            {c.kind} ({c.count})
          </text>
        ))}
        <g>
          {layout.edges.map(({ edge, from, to }) => {
            const active = selected && (edge.source === selected || edge.target === selected);
            return (
              <path
                key={edge.id}
                d={`M ${from.x + 150} ${from.y - 4} C ${from.x + 190} ${from.y - 4}, ${to.x - 30} ${to.y - 4}, ${to.x - 6} ${to.y - 4}`}
                fill="none"
                stroke={active ? "var(--accent)" : "var(--border-strong)"}
                strokeWidth={active ? 1.6 : 0.8}
                opacity={selected && !active ? 0.25 : 0.9}
              >
                <title>{`${edge.kind}`}</title>
              </path>
            );
          })}
        </g>
        <g>
          {layout.nodes.map(({ node, x, y }) => {
            const isSel = node.id === selected;
            const dim = selected && !isSel && !neighbours.has(node.id);
            return (
              <g
                key={node.id}
                role="button"
                tabIndex={0}
                aria-label={`${node.kind} ${node.name}${node.path ? ` in ${node.path}` : ""}`}
                aria-pressed={isSel}
                onClick={(e) => { e.stopPropagation(); onSelect(node.id); }}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(node.id); } }}
                opacity={dim ? 0.35 : 1}
                className="cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                <circle cx={x} cy={y - 4} r={isSel ? 5 : 3.5} fill={KIND_COLOR[node.kind] ?? "var(--muted)"} stroke={isSel ? "var(--fg)" : "none"} />
                <text x={x + 9} y={y} fill={isSel ? "var(--fg)" : "var(--muted)"} fontSize={11} fontFamily="var(--font-mono)">
                  {node.name.length > 22 ? `${node.name.slice(0, 21)}…` : node.name}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
