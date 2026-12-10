"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitBranch, Network, Upload } from "lucide-react";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { CodeBlock } from "@/components/ui/code";
import { SourcePreview } from "@/components/xray/source-preview";
import { DataTable, Pager, TabPanel, Tabs } from "@/components/ui/data";
import { Field, Input, Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, ButtonLink, Hash, KeyValue, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, LoadingBlock, QueryState } from "@/components/ui/states";
import { ApiError, itemsOf } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
import type { Analysis, Json } from "@/lib/api/types";
import { formatBytes, formatDateTime, humanize, relativeTime } from "@/lib/format";

export default function RepositoryPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const client=useQueryClient();
  const analyses = useQuery({ queryKey: ["analyses", projectId], queryFn: ({ signal }) => repository.analyses(projectId, signal) });
  const imports = useQuery({
    queryKey: ["imports", projectId],
    queryFn: ({ signal }) => repository.imports(projectId, signal),
    refetchInterval: (q) => (itemsOf(q.state.data).some((r) => ["pending", "queued", "running"].includes(r.status)) ? 3000 : false),
  });
  const completedImports=itemsOf(imports.data).filter(r => r.status === "completed").map(r => r.id).join(",");
  useEffect(() => {if(completedImports) void client.invalidateQueries({queryKey:["analyses",projectId]});},[completedImports,client,projectId]);
  const [selected, setSelected] = useState<string | null>(null);
  const list = itemsOf(analyses.data);
  const current = list.find((a) => a.id === selected) ?? list[0] ?? null;
  return (
    <div className="space-y-4">
      <PageHeader
        title="Project Intelligence"
        description="Repository understanding from static analysis of an immutable snapshot. No repository code is executed; heuristic results are labelled as indicators."
        actions={current ? <>
          <ButtonLink href={`/projects/${projectId}/understand`}>Understand source</ButtonLink>
          <ButtonLink href={`/projects/${projectId}/xray?analysis=${current.id}`}><Network className="size-4" aria-hidden /> Open Project X-Ray</ButtonLink>
        </> : undefined}
      />
      <ImportPanel projectId={projectId} />
      <Panel title="Import history" bodyClassName="p-0">
        <QueryState query={imports} isEmpty={(d) => itemsOf(d).length === 0} empty={<EmptyState title="No imports yet" description="Import a public GitHub repository or upload a zip archive." />} compact>
          {(d) => (
            <DataTable caption="Imports" rows={itemsOf(d)} rowKey={(r) => r.id} rowHref={(r) => `/projects/${projectId}/workflows/${r.id}`} pageSize={10}
              columns={[
                { key: "src", header: "Source", cell: (r) => String((r.input as Json).repository_url ?? (r.input as Json).source ?? "archive") },
                { key: "status", header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
                { key: "err", header: "Detail", cell: (r) => <span className="text-xs text-muted">{r.error_message ?? (r.reused_snapshot ? "Reused an identical snapshot" : "")}</span>, hideBelow: "md" },
                { key: "when", header: "Started", cell: (r) => <span className="text-xs text-muted">{relativeTime(r.created_at)}</span>, hideBelow: "sm" },
              ]} />
          )}
        </QueryState>
      </Panel>
      <QueryState query={analyses} isEmpty={(d) => itemsOf(d).length === 0} empty={<Panel><EmptyState title="No analyses yet" description="An analysis is created when an import completes." /></Panel>}>
        {() => (
          <>
            {list.length > 1 && (
              <label className="flex items-center gap-2 text-xs text-muted">
                Analysis
                <Select value={current?.id ?? ""} onChange={(e) => setSelected(e.target.value)} className="w-80">
                  {list.map((a) => <option key={a.id} value={a.id}>{formatDateTime(a.created_at)} · {a.status}</option>)}
                </Select>
              </label>
            )}
            {current && <AnalysisView projectId={projectId} analysis={current} />}
          </>
        )}
      </QueryState>
    </div>
  );
}

function ImportPanel({ projectId }: { projectId: string }) {
  const client = useQueryClient();
  const [url, setUrl] = useState("");
  const [ref, setRef] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const done = () => void client.invalidateQueries({ queryKey: ["imports", projectId] });
  const github = useMutation({ mutationFn: () => repository.importGithub(projectId, { repository_url: url.trim(), ref: ref.trim() || null }), onSuccess: done });
  const archive = useMutation({ mutationFn: () => repository.importArchive(projectId, file as File), onSuccess: done });
  const error = (github.error ?? archive.error) as ApiError | null;
  return (
    <Panel title="Import a repository" description="Public GitHub repositories (exact commit) or a zip archive. Private repositories need a credentials vault, which is not configured.">
      <div className="grid gap-4 md:grid-cols-2">
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); github.mutate(); }}>
          <Field label="Public GitHub repository URL">{(p) => <Input {...p} type="url" placeholder="https://github.com/owner/repo" value={url} onChange={(e) => setUrl(e.target.value)} />}</Field>
          <Field label="Branch, tag or commit (optional)">{(p) => <Input {...p} value={ref} onChange={(e) => setRef(e.target.value)} />}</Field>
          <Button type="submit" variant="primary" disabled={!url.trim() || github.isPending}><GitBranch className="size-3.5" aria-hidden /> Import from GitHub</Button>
        </form>
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (file) archive.mutate(); }}>
          <Field label="Zip archive" hint="Uploaded through the server; size and safety limits are enforced by the API.">
            {(p) => <input {...p} type="file" accept=".zip,application/zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block w-full text-xs text-muted file:mr-3 file:rounded-md file:border file:border-border file:bg-surface-2 file:px-3 file:py-1.5 file:text-fg" />}
          </Field>
          <Button type="submit" disabled={!file || archive.isPending}><Upload className="size-3.5" aria-hidden /> Upload archive</Button>
        </form>
      </div>
      {(github.isSuccess || archive.isSuccess) && <p role="status" className="mt-3 text-xs text-success">Import started. Progress appears in the history below.</p>}
      {error && <Notice tone="danger" className="mt-3" title="The import was not started">{error.detail}</Notice>}
    </Panel>
  );
}

function AnalysisView({ projectId, analysis }: { projectId: string; analysis: Analysis }) {
  const [tab, setTab] = useState("overview");
  const snapshot = useQuery({ queryKey: ["snapshot", projectId, analysis.snapshot_id], queryFn: ({ signal }) => repository.snapshot(projectId, analysis.snapshot_id, signal) });
  const stats = analysis.stats as { findings_by_severity?: Record<string, number>; graph?: { nodes: number; edges: number } };
  return (
    <Panel
      title="Analysis"
      description={`Analyzer ${analysis.analyzer_version} · ${formatDateTime(analysis.completed_at ?? analysis.created_at)}`}
      actions={<StatusBadge status={analysis.status} />}
    >
      <Tabs label="Analysis sections" value={tab} onChange={setTab} tabs={[
        { id: "overview", label: "Overview" },
        { id: "files", label: "Files" },
        { id: "dependencies", label: "Dependencies" },
        { id: "api", label: "API & database" },
        { id: "architecture", label: "Architecture" },
        { id: "findings", label: "Risk indicators", count: Object.values(stats.findings_by_severity ?? {}).reduce((a, b) => a + b, 0) },
        { id: "docs", label: "Documentation" },
      ]} />
      <TabPanel id={tab}>
        {tab === "overview" && (
          <QueryState query={snapshot}>
            {(s) => (
              <div className="space-y-4">
                <KeyValue columns={3} items={[
                  ["Source", s.repository_url ?? humanize(s.source_type)],
                  ["Commit", s.commit_sha ? <Hash key="c" value={s.commit_sha} label="commit" /> : "— (archive upload)"],
                  ["Ref", s.ref ?? "—"],
                  ["Files analysed", s.file_count],
                  ["Size", formatBytes(s.total_bytes)],
                  ["Manifest", <Hash key="m" value={s.manifest_sha256} label="manifest hash" />],
                  ["Graph", stats.graph ? `${stats.graph.nodes} nodes · ${stats.graph.edges} edges` : "—"],
                  ["Skipped", Object.entries(s.skipped).map(([k, v]) => `${humanize(k)}: ${v}`).join(" · ") || "none"],
                ]} />
                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-subtle">Languages (files)</h3>
                  <ul className="space-y-1.5">
                    {Object.entries(s.languages).sort((a, b) => b[1] - a[1]).map(([lang, n]) => (
                      <li key={lang} className="flex items-center gap-2 text-xs">
                        <span className="w-28 truncate">{lang}</span>
                        <span className="h-1.5 rounded bg-accent" style={{ width: `${Math.max(4, (n / Math.max(1, s.file_count)) * 240)}px` }} aria-hidden />
                        <span className="tabular text-muted">{n}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
          </QueryState>
        )}
        {tab === "files" && <FilesTab projectId={projectId} snapshotId={analysis.snapshot_id} />}
        {tab === "dependencies" && <ReportTab projectId={projectId} analysisId={analysis.id} kind="dependencies" render={(r) => <DependenciesView report={r} />} />}
        {tab === "api" && <ReportTab projectId={projectId} analysisId={analysis.id} kind="api-database" render={(r) => <ApiDbView report={r} />} />}
        {tab === "architecture" && <ReportTab projectId={projectId} analysisId={analysis.id} kind="architecture" render={(r) => <ArchitectureReport report={r} />} />}
        {tab === "findings" && <FindingsTab projectId={projectId} analysisId={analysis.id} />}
        {tab === "docs" && <DocsTab projectId={projectId} analysisId={analysis.id} />}
      </TabPanel>
    </Panel>
  );
}

function FilesTab({ projectId, snapshotId }: { projectId: string; snapshotId: string }) {
  const [path, setPath] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const [language, setLanguage] = useState("");
  const files = useQuery({ queryKey: ["files", projectId, snapshotId, offset, language], queryFn: ({ signal }) => repository.files(projectId, snapshotId, { offset, limit: 50, language: language || undefined }, signal) });
  return (
    <div>
      <label className="mb-2 flex items-center gap-2 text-xs text-muted">Language <Input className="w-40" value={language} onChange={(e) => { setOffset(0); setLanguage(e.target.value.trim()); }} placeholder="e.g. python" /></label>
      <QueryState query={files} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <>
            <DataTable caption="Snapshot files" rows={d.items} rowKey={(f) => f.path}
              columns={[
                { key: "path", header: "Path", cell: (f) => f.content_status === "stored"
                  ? <button className="font-mono text-xs text-accent underline" onClick={() => setPath(f.path)}>{f.path}</button>
                  : <span className="font-mono text-xs">{f.path}</span> },
                { key: "lang", header: "Language", cell: (f) => f.language },
                { key: "cat", header: "Category", cell: (f) => humanize(f.category), hideBelow: "md" },
                { key: "content", header: "Content", cell: (f) => <StatusBadge status={f.content_status === "stored" ? "succeeded" : "skipped"} label={humanize(f.content_status)} /> },
                { key: "size", header: "Size", cell: (f) => <span className="tabular text-xs">{formatBytes(f.size_bytes)}</span>, hideBelow: "sm" },
              ]} />
            <Pager label="Files" total={d.total} limit={d.limit} offset={d.offset} onChange={setOffset} />
            {path && <SourcePreview key={`${snapshotId}/${path}`} projectId={projectId} snapshotId={snapshotId} path={path} />}
          </>
        )}
      </QueryState>
    </div>
  );
}

function ReportTab({ projectId, analysisId, kind, render }: { projectId: string; analysisId: string; kind: string; render: (r: Json) => React.ReactNode }) {
  const report = useQuery({ queryKey: ["repo-report", projectId, analysisId, kind], queryFn: ({ signal }) => repository.report(projectId, analysisId, kind, signal) });
  return <QueryState query={report}>{(r) => <>{render(r)}</>}</QueryState>;
}

function Basis({ value }: { value: unknown }) {
  if (!value) return null;
  const s = String(value);
  const tone = s.startsWith("declared") || s === "resolved" || s === "full" ? "success" : s.startsWith("derived") ? "info" : "warning";
  return <Badge tone={tone} title="Evidence basis">{s}</Badge>;
}

function DependenciesView({ report }: { report: Json }) {
  const manifests = (report.manifests as Json[] | undefined) ?? [];
  const rows = manifests.flatMap((m) => ((m.dependencies as Json[]) ?? []).map((d) => d));
  return (
    <div className="space-y-2">
      {typeof report.note === "string" && <Notice tone="info">{report.note}</Notice>}
      <DataTable caption="Declared dependencies" rows={rows} rowKey={(d) => `${d.manifest}:${d.name}:${d.line}`} pageSize={25} empty={<EmptyState title="No dependency manifests found" />}
        columns={[
          { key: "name", header: "Package", cell: (d) => <span className="font-mono text-xs">{String(d.name)}</span> },
          { key: "spec", header: "Spec", cell: (d) => <span className="font-mono text-xs">{String(d.spec ?? "")}</span> },
          { key: "eco", header: "Ecosystem", cell: (d) => String(d.ecosystem) },
          { key: "scope", header: "Scope", cell: (d) => String(d.scope ?? ""), hideBelow: "sm" },
          { key: "pinned", header: "Pinned", cell: (d) => (d.pinned ? <Badge tone="success">pinned</Badge> : <Badge tone="warning">unpinned</Badge>) },
          { key: "src", header: "Declared in", cell: (d) => <span className="font-mono text-xs">{String(d.manifest)}:{String(d.line)}</span>, hideBelow: "md" },
        ]} />
      <p className="text-[11px] text-subtle">Declared in manifests (evidence: file and line). Vulnerability verdicts come from Quality Guardian, not from this view.</p>
    </div>
  );
}

function ApiDbView({ report }: { report: Json }) {
  const routes = (report.routes as Json[] | undefined) ?? [];
  const models = (report.models as Json[] | undefined) ?? [];
  const migrations = (report.migrations as Json[] | undefined) ?? [];
  return (
    <div className="space-y-4">
      {typeof report.note === "string" && <Notice tone="info">{report.note}</Notice>}
      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-subtle">API routes ({routes.length})</h3>
        <DataTable caption="API routes" rows={routes} rowKey={(r) => `${r.method}:${r.path}:${r.file}:${r.line}`} empty={<EmptyState title="No routes detected" />}
          columns={[
            { key: "m", header: "Method", cell: (r) => <Badge>{String(r.method ?? "?")}</Badge> },
            { key: "p", header: "Path", cell: (r) => <span className="font-mono text-xs">{String(r.path ?? r.route ?? "")}</span> },
            { key: "f", header: "Evidence", cell: (r) => <span className="font-mono text-xs">{String(r.file ?? r.path_file ?? "")}{r.line ? `:${r.line}` : ""}</span>, hideBelow: "sm" },
            { key: "b", header: "Basis", cell: (r) => <Basis value={r.support ?? r.basis ?? r.framework} />, hideBelow: "md" },
          ]} />
      </div>
      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-subtle">Database models ({models.length}) and migrations ({migrations.length})</h3>
        <DataTable caption="Database models" rows={models} rowKey={(m) => `${m.name}:${m.file}`} empty={<EmptyState title="No models detected" />}
          columns={[
            { key: "n", header: "Model / table", cell: (m) => <span className="font-mono text-xs">{String(m.table ?? m.name)}</span> },
            { key: "f", header: "Evidence", cell: (m) => <span className="font-mono text-xs">{String(m.file ?? "")}{m.line ? `:${m.line}` : ""}</span> },
            { key: "b", header: "Basis", cell: (m) => <Basis value={m.support ?? m.basis ?? m.orm} />, hideBelow: "sm" },
          ]} />
      </div>
    </div>
  );
}

function ArchitectureReport({ report }: { report: Json }) {
  const layers = report.layers as Json | undefined;
  const unknowns = report.unknowns as Json | undefined;
  const coupling = report.coupling as Json | undefined;
  return (
    <div className="space-y-4">
      {typeof report.overview === "string" ? <p className="text-[13px]">{report.overview}</p> : report.overview ? <CodeBlock>{JSON.stringify(report.overview, null, 2)}</CodeBlock> : null}
      {layers && (
        <div>
          <div className="mb-2 flex items-center gap-2"><h3 className="text-xs font-semibold uppercase tracking-wide text-subtle">Layers</h3><Basis value={layers.basis} /></div>
          <ul className="flex flex-wrap gap-2">
            {Object.entries((layers.files_by_layer as Record<string, number>) ?? {}).map(([k, v]) => <li key={k}><Badge>{k}: {v} files</Badge></li>)}
          </ul>
        </div>
      )}
      {Array.isArray(coupling?.cycles) && (coupling?.cycles as string[][]).length > 0 && (
        <Notice tone="warning" title="Import cycles (derived from static imports)">
          {(coupling?.cycles as string[][]).map((c) => c.join(" → ")).join(" · ")}
        </Notice>
      )}
      <DataTable caption="Components" rows={(report.components as Json[] | undefined) ?? []} rowKey={(c) => String(c.name)}
        columns={[
          { key: "n", header: "Component", cell: (c) => <span className="font-mono text-xs">{String(c.name)}</span> },
          { key: "l", header: "Layer", cell: (c) => String(c.layer ?? "—") },
          { key: "f", header: "Files", cell: (c) => <span className="tabular">{String(c.files ?? "")}</span> },
        ]} />
      {unknowns && (
        <Notice tone="incomplete" title="What static analysis could not determine">
          {String(unknowns.not_analyzed ?? "")}{" "}
          {Array.isArray(unknowns.heuristic_languages) && `Heuristic only: ${(unknowns.heuristic_languages as string[]).join(", ")}.`}
        </Notice>
      )}
    </div>
  );
}

function FindingsTab({ projectId, analysisId }: { projectId: string; analysisId: string }) {
  const findings = useQuery({ queryKey: ["repo-findings", projectId, analysisId], queryFn: ({ signal }) => repository.findings(projectId, analysisId, signal) });
  const [severity, setSeverity] = useState("");
  return (
    <QueryState query={findings} isEmpty={(d) => d.items.length === 0} empty={<EmptyState title="No risk indicators" />}>
      {(d) => (
        <div className="space-y-3">
          {d.note && <Notice tone="warning">{d.note}</Notice>}
          <label className="flex items-center gap-2 text-xs text-muted">Severity
            <Select value={severity} onChange={(e) => setSeverity(e.target.value)} className="w-36">
              <option value="">All</option>
              {["critical", "high", "medium", "low", "info"].map((s) => <option key={s} value={s}>{s}</option>)}
            </Select>
          </label>
          <ul className="space-y-2">
            {d.items.filter((f) => !severity || f.severity === severity).map((f) => (
              <li key={f.id} className="rounded-md border border-border bg-surface-2 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={f.severity} label={f.severity} />
                  <span className="text-[13px] font-medium">{f.title}</span>
                  <Badge>{f.category}</Badge>
                  <Badge title="Confidence">{f.confidence} confidence</Badge>
                  {f.static_indicator && <Badge tone="warning">static indicator, not confirmed</Badge>}
                </div>
                <p className="mt-1 text-xs text-muted">{f.description} · {f.recommendation}</p>
                <p className="mt-1 font-mono text-[11px] text-subtle">{f.evidence.map((e) => `${e.path}${e.line ? `:${e.line}` : ""}`).join(", ")} · rule {f.rule}</p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </QueryState>
  );
}

function DocsTab({ projectId, analysisId }: { projectId: string; analysisId: string }) {
  const docs = useQuery({ queryKey: ["repo-docs", projectId, analysisId], queryFn: ({ signal }) => repository.docs(projectId, analysisId, signal) });
  const names = ((docs.data?.items as { name: string }[] | undefined) ?? []).map((d) => d.name);
  const [chosen, setName] = useState<string | null>(null);
  const name = chosen ?? names[0] ?? null;
  const doc = useQuery({
    queryKey: ["repo-doc", projectId, analysisId, name],
    queryFn: async ({ signal }) => {
      const r = await fetch(`/api/bs/v1/projects/${projectId}/repository/analyses/${analysisId}/docs/${encodeURIComponent(name as string)}`, { signal });
      const type = r.headers.get("content-type") ?? "";
      if (!r.ok) throw new ApiError(r.status, "doc_unavailable", "The document could not be loaded.");
      return type.includes("json") ? ((await r.json()) as { content: string }).content : r.text();
    },
    enabled: Boolean(name),
  });
  return (
    <QueryState query={docs} isEmpty={() => names.length === 0} empty={<EmptyState title="No generated documentation" />}>
      {() => (
        <div className="grid gap-3 md:grid-cols-[180px_1fr]">
          <ul className="space-y-0.5" aria-label="Documents">
            {names.map((n) => (
              <li key={n}><button type="button" onClick={() => setName(n)} aria-current={n === name ? "true" : undefined} className={`w-full rounded px-2 py-1 text-left text-[13px] ${n === name ? "bg-accent-bg text-fg" : "text-muted hover:text-fg"}`}>{humanize(n)}</button></li>
            ))}
          </ul>
          <div>{doc.isPending ? <LoadingBlock /> : doc.data ? <CodeBlock label={`${name} documentation`} className="max-h-[640px] whitespace-pre-wrap">{doc.data}</CodeBlock> : <p className="text-xs text-danger">Unavailable.</p>}</div>
        </div>
      )}
    </QueryState>
  );
}

