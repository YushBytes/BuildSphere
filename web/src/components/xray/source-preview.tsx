"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { CodeBlock } from "@/components/ui/code";
import { Button, Panel } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { repository } from "@/lib/api/endpoints";

export function SourcePreview({ projectId, snapshotId, path, line = 1 }: {
  projectId: string; snapshotId: string; path: string; line?: number;
}) {
  const [start, setStart] = useState(Math.max(1, line));
  const source = useQuery({
    queryKey: ["snapshot-source", projectId, snapshotId, path, start],
    queryFn: ({ signal }) => repository.source(projectId, snapshotId, path, start, signal),
    gcTime: 0,
  });
  return <Panel title={path}>
    <QueryState query={source}>{(excerpt) => <div className="space-y-2">
      <p className="break-all font-mono text-xs text-muted">{excerpt.language} · SHA-256 {excerpt.sha256}</p>
      <CodeBlock label={`Source of ${path}`}>{excerpt.lines.map((text,i) => `${String(start+i).padStart(4)}  ${text}`).join("\n")}</CodeBlock>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={start <= 1} onClick={() => setStart(Math.max(1,start-120))}>Previous lines</Button>
        <Button size="sm" disabled={start+excerpt.lines.length > excerpt.total_lines || !excerpt.lines.length} onClick={() => setStart(start+excerpt.lines.length)}>Next lines</Button>
        <span className="text-xs text-muted">{excerpt.total_lines} lines</span>
      </div>
    </div>}</QueryState>
  </Panel>;
}
