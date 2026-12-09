"use client";

import { useMemo, useRef, useState } from "react";
import type { GraphNode } from "@/lib/api/types";
import { Button } from "@/components/ui/primitives";

const initialCamera = { yaw: Math.PI / 4, pitch: 0.6, zoom: 1, x: 0, y: 0 };
const limit = 144;

export default function CodeCity({ nodes, selected, onSelect }: {
  nodes: GraphNode[]; selected: string | null; onSelect: (id: string) => void;
}) {
  const files = useMemo(() => nodes.filter(n => n.kind === "file").sort((a, b) =>
    (a.path ?? a.name).localeCompare(b.path ?? b.name)), [nodes]);
  const [camera, setCamera] = useState(initialCamera);
  const [pan, setPan] = useState(false);
  const drag = useRef<{ x: number; y: number; moved: boolean; id: string | undefined } | null>(null);
  const visible = files.slice(0, limit);
  const width = Math.ceil(Math.sqrt(visible.length));
  const angle = camera.yaw;
  const scale = 340 / (width + 3) * camera.zoom;
  const depth = (x: number, z: number) => x * Math.sin(angle) + z * Math.cos(angle);
  function project(x: number, h: number, z: number) {
    return [
      300 + camera.x + scale * (x * Math.cos(angle) - z * Math.sin(angle)),
      210 + camera.y + scale * (depth(x, z) * Math.sin(camera.pitch) - h * Math.cos(camera.pitch)),
    ].join(",");
  }
  const buildings = visible.map((node, index) => {
    const x = index % width - (width - 1) / 2;
    const z = Math.floor(index / width) - (Math.ceil(visible.length / width) - 1) / 2;
    const bytes = node.attrs.size;
    const height = typeof bytes === "number" ? 0.1 + Math.log2(1 + Math.max(0, bytes)) / 7 : 0.1;
    const corners = [[x-.37,z-.37], [x+.37,z-.37], [x+.37,z+.37], [x-.37,z+.37]] as const;
    const roof = corners.map(([cx,cz]) => project(cx,height,cz));
    const base = corners.map(([cx,cz]) => project(cx,0,cz));
    const walls = corners.map(([cx,cz], i) => {
      const next = (i + 1) % 4;
      const [nx,nz] = corners[next]!;
      return { i, depth: depth((cx+nx)/2-x,(cz+nz)/2-z), points: [base[i], base[next], roof[next], roof[i]].join(" ") };
    }).filter(w => w.depth > 0);
    return { node, bytes, roof: roof.join(" "), walls, depth: depth(x,z) };
  }).sort((a,b) => a.depth-b.depth);

  if (!files.length) return <p className="p-5 text-sm text-muted">No files match these filters. Enable the file node kind or change your search.</p>;
  return <section aria-label="3D code city" className="overflow-hidden rounded-lg border border-border bg-surface">
    <div className="flex flex-wrap items-center gap-2 border-b border-border p-2">
      <Button size="sm" aria-pressed={pan} onClick={() => setPan(!pan)}>{pan ? "Pan tool" : "Orbit tool"}</Button>
      <Button size="sm" onClick={() => setCamera(c => ({ ...c, yaw: c.yaw + Math.PI/8 }))}>Rotate</Button>
      <Button size="sm" aria-label="Zoom in" onClick={() => setCamera(c => ({ ...c, zoom: Math.min(4,c.zoom*1.25) }))}>+</Button>
      <Button size="sm" aria-label="Zoom out" onClick={() => setCamera(c => ({ ...c, zoom: Math.max(.25,c.zoom/1.25) }))}>−</Button>
      <Button size="sm" onClick={() => setCamera(initialCamera)}>Reset view</Button>
    </div>
    <svg viewBox="0 0 600 360" role="group" aria-label="Select a building to inspect its file" className="block w-full touch-none bg-code"
      onPointerDown={e => {
        if (!e.isPrimary || e.button !== 0) return;
        drag.current = { x: e.clientX, y: e.clientY, moved: false, id: (e.target as Element).closest("g")?.dataset.node };
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={e => {
        const start = drag.current;
        if (!start || !e.isPrimary) return;
        const dx = e.clientX - start.x, dy = e.clientY - start.y;
        if (!start.moved && Math.hypot(dx,dy) < 4) return;
        start.moved = true; start.x = e.clientX; start.y = e.clientY;
        const units = 600 / Math.max(1,e.currentTarget.clientWidth);
        setCamera(c => pan ? { ...c, x: c.x+dx*units, y: c.y+dy*units } :
          { ...c, yaw: c.yaw+dx*.01, pitch: Math.min(1.4,Math.max(.15,c.pitch+dy*.006)) });
      }}
      onPointerUp={e => {
        if (!e.isPrimary) return;
        if (drag.current?.id && !drag.current.moved) onSelect(drag.current.id);
        drag.current = null;
      }} onLostPointerCapture={() => { drag.current = null; }}>
      {buildings.map(({node, bytes, roof, walls}) =>
        <g key={node.id} data-node={node.id} role="button" tabIndex={0} aria-label={node.path ?? node.name}
          aria-pressed={node.id === selected} className="cursor-pointer focus-visible:stroke-current"
          style={{ color: node.id === selected ? "var(--warning)" : "var(--accent)" }}
          onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(node.id); } }}>
          <title>{node.path ?? node.name} · {typeof bytes === "number" ? bytes + " bytes" : "Unknown size"}</title>
          {walls.map(w => <polygon key={w.i} points={w.points} fill={w.i % 2 ? "color-mix(in srgb, currentColor 65%, black)" : "color-mix(in srgb, currentColor 40%, black)"} />)}
          <polygon points={roof} fill="currentColor" />
        </g>)}
    </svg>
    <p className="border-t border-border p-3 text-xs text-muted">Each building is a file. Height shows byte size on a logarithmic scale. Showing {visible.length} of {files.length} matching files in path order.</p>
  </section>;
}
