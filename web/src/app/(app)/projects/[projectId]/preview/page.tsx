"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Braces, Monitor, Play, RotateCw, ShieldCheck, Smartphone, Square, Tablet, Terminal } from "lucide-react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { ApiError, itemsOf, request } from "@/lib/api/client";
import { repository } from "@/lib/api/endpoints";
import styles from "./preview.module.css";
import { PrivateBrowser } from "@/components/projects/private-browser";

type Recipe = {
  interactive?: boolean;
  entry?: string; stack: string | null; blockers: string[]; build?: string; database?: string; ecosystem?: string; dependencies?: string[];
  environment: {name: string; disposable_default: boolean}[];
  runtime: {available: boolean; reason: string | null}; ttl_seconds: number;
};
type Run = {id: string; version_id: string; stage: string; reason?: string; health_status?: number; expires_at: string};
type Observation = {status: number; document: string; bytes: number; run_id: string; version_id: string};
type Diagnostic = {hypothesis: string; next_check: string; citations: string[]; evidence: Record<string, unknown>};
const devices = [
  {name: "Desktop", width: 1280, icon: Monitor},
  {name: "Tablet", width: 768, icon: Tablet},
  {name: "Mobile", width: 390, icon: Smartphone},
];
const frameHeight = 510;
const stageNames: Record<string, string> = {
  queued: "Queued", materializing: "Staging source", starting: "Building and checking health", running: "Running",
  stopping: "Stopping", stopped: "Stopped", expired: "Expired", failed: "Failed", cleanup_pending: "Cleanup pending",
};
const active = ["queued", "materializing", "starting", "running", "stopping", "cleanup_pending"];
const frameHead = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><style>body{margin:0;padding:clamp(20px,5vw,64px);background:#f6f8f7;color:#192927;font:16px/1.6 system-ui;overflow-wrap:anywhere}pre{white-space:pre-wrap}h1,h2,h3{line-height:1.15}table{border-collapse:collapse}td,th{padding:.4rem;border:1px solid #cbd7d2}</style></head><body>`;

export default function PreviewPage() {
  const {projectId} = useParams<{projectId: string}>();
  const queryClient = useQueryClient();
  const base = `/v1/projects/${projectId}/preview`;
  const [selected, setSelected] = useState("");
  const [device, setDevice] = useState(0);
  const [path, setPath] = useState("/");
  const [route, setRoute] = useState("/");
  const [navigationKey, setNavigationKey] = useState(0);
  const [panel, setPanel] = useState<"services" | "logs" | "diagnostics">("services");
  const [passive, setPassive] = useState(false);
  const canvas = useRef<HTMLDivElement>(null);
  const [canvasWidth, setCanvasWidth] = useState(0);
  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setCanvasWidth(entry?.contentRect.width ?? 0));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const snapshots = useQuery({queryKey:["preview-snapshots", projectId], queryFn:({signal}) => repository.snapshots(projectId, signal)});
  const versions = itemsOf(snapshots.data);
  const version = selected || versions[0]?.id || "";
  const runKey = ["private-preview", projectId];
  const current = useQuery<Run | null>({queryKey:runKey, retry:false, refetchInterval: query => active.includes(query.state.data?.stage ?? "") ? 1600 : false,
    queryFn: async ({signal}) => {
      try { return await request<Run>(`${base}/runs/current`, {signal, retries:0}); }
      catch (error) { if (error instanceof ApiError && error.status === 404) return null; throw error; }
    }});
  const run = current.data;
  const matching = run && run.version_id === version ? run : null;
  const recipe = useQuery({queryKey:["preview-recipe", projectId, version], enabled:!!version,
    queryFn:({signal}) => request<Recipe>(`${base}/versions/${version}`, {signal, retries:0, timeoutMs:40_000})});
  const live = useQuery({queryKey:["preview-observation", projectId, matching?.id, route], enabled:matching?.stage === "running", retry:false,
    queryFn:({signal}) => request<Observation>(`${base}/runs/${matching!.id}/observe`, {method:"POST", body:{version_id:version, path:route}, signal})});
  const logs = useQuery({queryKey:["preview-logs", projectId, matching?.id], enabled:!!matching && panel === "logs",
    refetchInterval:active.includes(matching?.stage ?? "") ? 2200 : false,
    queryFn:({signal}) => request<{text:string}>(`${base}/runs/${matching!.id}/logs`, {signal, retries:0})});
  const change = useMutation({mutationFn:async (action: "start" | "stop" | "restart") => {
    if (action !== "start" && run) {
      const stopped = await request<Run>(`${base}/runs/${run.id}/stop`, {method:"POST", body:{version_id:run.version_id}});
      queryClient.setQueryData(runKey, stopped);
      if (action === "stop" || stopped.stage !== "stopped") return stopped;
    }
    return request<Run>(`${base}/runs`, {method:"POST", body:{version_id:version}, timeoutMs:50_000});
  }, onSuccess: value => queryClient.setQueryData(runKey, value), onSettled:() => void queryClient.invalidateQueries({queryKey:runKey})});
  const diagnostic = useMutation({mutationFn: (activeRun: Run) => request<Diagnostic>(`${base}/runs/${activeRun.id}/diagnose`,
    {method:"POST", body:{version_id:activeRun.version_id}, timeoutMs:100_000})});
  const canStart = recipe.data?.runtime.available && recipe.data.stack && !recipe.data.blockers.length && !active.includes(run?.stage ?? "");
  const document = matching?.stage === "running" && live.data && live.data.run_id === matching.id && live.data.version_id === version ? live.data : null;
  const viewport = devices[device]!;
  const frameScale = canvasWidth ? Math.min(1, canvasWidth / viewport.width) : 1;
  const error = change.error ?? current.error ?? recipe.error ?? snapshots.error;

  return <section className={styles.workspace} aria-labelledby="deployment-preview-heading">
    <header className={styles.hero}>
      <div className={styles.title}><ShieldCheck size={17} aria-hidden="true"/><span>Private runtime</span><h1 id="deployment-preview-heading">Deployment Preview</h1></div>
      <div className={styles.controls}>
        <label>Source version<select value={version} onChange={event => {setSelected(event.target.value); setPath("/"); setRoute("/"); diagnostic.reset();}} disabled={!versions.length}>
          {!versions.length && <option value="">No imported source</option>}
          {versions.map(item => <option key={item.id} value={item.id}>{item.ref ?? item.commit_sha?.slice(0,12) ?? item.manifest_sha256.slice(0,12)}</option>)}
        </select></label>
        <button className={styles.primary} disabled={!canStart || change.isPending} onClick={() => {diagnostic.reset(); change.mutate("start");}}><Play size={15}/> Start</button>
        <button disabled={!run || !active.includes(run.stage) || change.isPending} onClick={() => change.mutate("stop")}><Square size={14}/> Stop</button>
        <button disabled={!matching || !["running","stopped","failed","expired"].includes(matching.stage) || !recipe.data?.runtime.available || change.isPending}
          onClick={() => {diagnostic.reset(); change.mutate("restart");}}><RotateCw size={15}/> Restart</button>
      </div>
    </header>
    {error && <p role="alert" className={styles.alert}>{error.message}</p>}
    {run && !matching && active.includes(run.stage) && <p role="status" className={styles.alert}>A preview for a different source version is active. Stop it before starting this version.</p>}
    <div className={styles.stage}>
      <section className={styles.viewer} aria-label="Application viewport">
        <div className={styles.toolbar}>
          <div role="group" aria-label="Viewport size" className={styles.devices}>{devices.map((item,index) => <button key={item.name} aria-pressed={device===index} onClick={() => setDevice(index)}><item.icon size={17}/><span>{item.name}</span></button>)}</div>
          <form className={styles.address} onSubmit={event => {event.preventDefault(); setNavigationKey(value => value + 1); if (route===path) void live.refetch(); else setRoute(path);}}>
            <label htmlFor="preview-path">Path</label><input id="preview-path" value={path} onChange={event => setPath(event.target.value)} maxLength={256} required disabled={matching?.stage!=="running"}/>
            <button type="submit" disabled={matching?.stage!=="running"}>Open</button>
          </form>
        </div>
        <div className={styles.canvas} ref={canvas}>
          {matching?.stage === "running" && recipe.data?.interactive && !passive ? <PrivateBrowser key={matching.id} base={base} run={matching.id} version={version} width={viewport.width} path={route} navigationKey={navigationKey}/> : document ? <div className={styles.frameBody} style={{width: viewport.width * frameScale, height: frameHeight * frameScale}}>
            <iframe title={`${viewport.name} private application preview`} width={viewport.width} height={frameHeight}
              style={{transform: `scale(${frameScale})`}} sandbox="" referrerPolicy="no-referrer" srcDoc={`${frameHead}${document.document}</body></html>`}/>
          </div> : <div className={styles.empty}>
            <Monitor size={38} strokeWidth={1.15}/><h2>{matching ? stageNames[matching.stage] ?? matching.stage : "No application running"}</h2>
            <p>{live.error?.message ?? matching?.reason ?? recipe.data?.runtime.reason ?? recipe.data?.blockers[0] ?? (version ? "Start the selected source version to view its actual HTTP response." : "Import a source version to check whether it can run here.")}</p>
            {snapshots.isSuccess && versions.length === 0 && (
              <Link className={styles.emptyAction} href={`/projects/${projectId}/repository#source-acquisition`}>Import a source version</Link>
            )}
          </div>}
        </div>
        {matching?.stage === "running" && (
          <nav className={styles.handoff} aria-label="Test this private preview">
            <span>Test running version <code>{version.slice(0, 12)}</code></span>
            {recipe.data?.interactive && <Link href={`/projects/${projectId}/user-testing`} prefetch={false}>Browser journeys</Link>}
            <Link href={`/projects/${projectId}/backend-testing`} prefetch={false}>API workflows</Link>
          </nav>
        )}
        <footer className={styles.frameFooter}><span>{viewport.width} px viewport · {recipe.data?.interactive && !passive ? "Isolated interactive browser" : "Restricted HTML viewer"}</span>
          {recipe.data?.interactive && <button onClick={() => setPassive(value => !value)}>{passive ? "Interactive browser" : "Passive fallback"}</button>}
          <span>{document ? `HTTP ${document.status} · ${document.bytes.toLocaleString()} bytes` : "Awaiting an application response"}</span></footer>
      </section>
      <aside className={styles.inspector} aria-label="Runtime inspector">
        <div className={styles.tabs} role="group" aria-label="Runtime details">
          <button aria-pressed={panel==="services"} onClick={() => setPanel("services")}><Activity size={15}/> Services</button>
          <button aria-pressed={panel==="logs"} onClick={() => setPanel("logs")}><Terminal size={15}/> Logs</button>
          <button aria-pressed={panel==="diagnostics"} onClick={() => setPanel("diagnostics")}><Braces size={15}/> Diagnose</button>
        </div>
        {panel==="services" && <div className={styles.detail}>
          <h2>Runtime status</h2><p role="status" className={styles.status} data-running={matching?.stage==="running"}>{matching ? stageNames[matching.stage] : "Inactive"}</p>
          <dl><dt>Isolation</dt><dd>{recipe.data?.runtime.available ? "gVisor · network disabled" : "Hardened runtime unavailable"}</dd>
          <dt>Recipe</dt><dd>{({python:"Python WSGI", static:"Static HTML", vite:"React / Vite", express:"Express", flask:"Flask"} as Record<string,string>)[recipe.data?.stack ?? ""] ?? "No supported recipe detected"}</dd>
          {recipe.data?.ecosystem && !recipe.data.stack && <><dt>Detected ecosystem</dt><dd>{recipe.data.ecosystem}</dd></>}
          {recipe.data?.build && <><dt>Build</dt><dd>{recipe.data.build}</dd></>}
          {recipe.data?.database && <><dt>Database</dt><dd>{recipe.data.database}</dd></>}
          {matching?.health_status && <><dt>Startup health</dt><dd>HTTP {matching.health_status}</dd></>}
          {matching && <><dt>Expires</dt><dd>{new Date(matching.expires_at).toLocaleTimeString()}</dd></>}
          </dl>
          {!!recipe.data?.environment.length && <><h3>Environment names</h3><ul>{recipe.data.environment.map(env => <li key={env.name}><code>{env.name}</code> <small>{env.disposable_default ? "Disposable default" : "Unavailable"}</small></li>)}</ul></>}
          {!!recipe.data?.dependencies?.length && <><h3>Declared dependencies</h3><ul>{recipe.data.dependencies.map(name => <li key={name}><code>{name}</code></li>)}</ul></>}
          {recipe.data?.blockers.map(blocker => <p key={blocker} className={styles.alert}>{blocker}</p>)}
        </div>}
        {panel==="logs" && <div className={styles.detail}><h2>Runtime logs</h2><pre className={styles.logs} tabIndex={0}>{logs.error?.message ?? (logs.data?.text || "No runtime output is available.")}</pre></div>}
        {panel==="diagnostics" && <div className={styles.detail}><h2>Runtime diagnostics</h2>
          <p>Local AI uses the selected source and recorded runtime state to suggest a check.</p>
          <button disabled={!matching || diagnostic.isPending} onClick={() => diagnostic.mutate(matching!)}>{diagnostic.isPending ? "Reviewing evidence…" : "Diagnose this run"}</button>
          {diagnostic.error && <p role="alert">{diagnostic.error.message}</p>}
          {diagnostic.data && <><h3>AI hypothesis</h3><p>{diagnostic.data.hypothesis}</p><h3>Next check</h3><p>{diagnostic.data.next_check}</p>
          {diagnostic.data.citations.map(id => <details key={id}><summary>{id==="R1" ? "Runtime observation" : "Immutable source excerpt"}</summary><pre className={styles.logs}>{JSON.stringify(diagnostic.data!.evidence[id],null,2)}</pre></details>)}</>}
        </div>}
      </aside>
    </div>
  </section>;
}
