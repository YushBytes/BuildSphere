"use client";

import {useMutation,useQuery,useQueryClient} from "@tanstack/react-query";
import {ArrowUpRight,Check,FileArchive,FolderOpen,GitBranch,Globe,ScanLine,Square,RotateCcw} from "lucide-react";
import Link from "next/link";
import {useSearchParams,useRouter,usePathname} from "next/navigation";
import {useEffect,useRef,useState} from "react";
import {useSession} from "@/components/providers";
import {ConfirmDialog} from "@/components/ui/dialog";
import {Field,Input,Textarea} from "@/components/ui/form";
import {Button,ButtonLink,Notice,StatusBadge} from "@/components/ui/primitives";
import {ErrorState} from "@/components/ui/states";
import {SourcePreview} from "@/components/workspace/source-preview";
import {acquisition,peekAcquisitionDraft,takeAcquisitionDraft,type AcquisitionSummary,type SourceMode} from "@/lib/api/acquisition";
import {platform,repository,runs} from "@/lib/api/endpoints";
import {folderSelection,packageFolder} from "@/lib/source-archive";
import {formatBytes,humanize} from "@/lib/format";
import {TERMINAL_RUN} from "@/lib/status";
import styles from "./workbench.module.css";

const MODES=[{id:"github",label:"GitHub",icon:GitBranch},{id:"archive",label:"Archive",icon:FileArchive},{id:"folder",label:"Local folder",icon:FolderOpen},{id:"website",label:"Website / API URL",icon:Globe},{id:"api",label:"API specification",icon:ScanLine}] as const;
const STAGES:Record<string,string>={import:"Acquire and validate source",inventory:"Build the source inventory",static:"Parse supported source",dependencies:"Read declared dependencies",api_db:"Extract API and schema declarations",architecture:"Resolve source structure",risks:"Check static indicators",graph:"Construct evidence-backed relationships",report:"Finalize shared intelligence"};

export function AcquisitionWorkbench({projectId}:{projectId:string}){
 const params=useSearchParams(),router=useRouter(),pathname=usePathname(),client=useQueryClient();
 const {session}=useSession();
 const [handoff]=useState(()=>peekAcquisitionDraft(session?.userId??"",projectId));
 const [mode,setMode]=useState<SourceMode>(()=>handoff?.mode??(MODES.some(item=>item.id===params.get("source"))?params.get("source") as SourceMode:"github"));
 const [url,setUrl]=useState(handoff&&handoff.mode!=="api"?handoff.text:params.get("input")??""),[revision,setRevision]=useState(""),[credential,setCredential]=useState("");
 const [file,setFile]=useState<File|null>(null),[folder,setFolder]=useState<File[]>([]),[document,setDocument]=useState(handoff?.mode==="api"?handoff.text:"");
 const [action,setAction]=useState<"cancel"|"resume"|"reanalyze"|null>(null),[localError,setLocalError]=useState("");
 const attempt=useRef<string|null>(null);
 const progressRef=useRef<HTMLElement|null>(null);
 const capabilities=useQuery({queryKey:["acquisition-capabilities",session?.userId,projectId],queryFn:({signal})=>acquisition.capabilities(projectId,signal)});
 const project=useQuery({queryKey:["project",projectId],queryFn:({signal})=>platform.project(projectId,signal)});
 async function readSpecification(selected:File){
  setLocalError("");
  if(selected.size>(capabilities.data?.limits.api_document_bytes??524288)){setLocalError("The API document exceeds the configured limit.");return;}
  try{setDocument(await selected.text());attempt.current=null;}
  catch{setLocalError("The selected API specification could not be read. Choose the file again.");}
 }
 useEffect(()=>{if(handoff&&session?.userId)takeAcquisitionDraft(session.userId,projectId);},[handoff,session?.userId,projectId]);
 const preview=useMutation({mutationFn:(variables:{url:string;ref:string;credential:string})=>acquisition.preview(projectId,{kind:"github",url:variables.url,ref:variables.ref||null,credential_ref:variables.credential||null})});
 const verified=preview.data&&preview.variables?.url===url.trim()&&preview.variables?.ref===revision.trim()&&preview.variables?.credential===credential.trim()?preview.data:null;
 const started=useMutation({mutationFn:async()=>{
   setLocalError("");const key=attempt.current??crypto.randomUUID();attempt.current=key;
   if(mode==="github"){
    if(!verified?.verified||!verified.commit_sha)throw new Error("Validate this repository and source revision before acquiring it.");
    return acquisition.github(projectId,{repository_url:verified.url,ref:revision.trim()||null,expected_commit_sha:verified.commit_sha,...(credential.trim()?{credential_ref:credential.trim()}:{})},key);
   }
   if(mode==="website")return acquisition.website(projectId,url.trim(),key);
   if(mode==="api"){
    if(!document.trim())throw new Error("Paste or choose an API specification.");
    if(new TextEncoder().encode(document).length>(capabilities.data?.limits.api_document_bytes??0))throw new Error("The API specification exceeds the configured document limit.");
    return acquisition.specification(projectId,document,key);
   }
   const selected=mode==="folder"?await packageFolder(folder,capabilities.data!.limits.archive_bytes,capabilities.data!.limits.files):file;
   if(!selected)throw new Error("Choose source to acquire.");
   if(selected.size>capabilities.data!.limits.archive_bytes)throw new Error("The archive exceeds the configured upload limit.");
   return acquisition.archive(projectId,selected,key);
 },onSuccess:async run=>{
   attempt.current=null;const next=new URLSearchParams(params);next.set("import",run.id);next.set("source",mode);next.delete("input");router.replace(`${pathname}?${next}`,{scroll:false});
   await client.invalidateQueries({queryKey:["imports",projectId]});
 }});
 const runId=params.get("import")??started.data?.id;
 useEffect(()=>{if(runId)progressRef.current?.scrollIntoView({block:"start",behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"});},[runId]);
 const progress=useQuery({queryKey:["acquisition-run",session?.userId,projectId,runId],queryFn:({signal})=>repository.importRun(projectId,runId!,signal),enabled:Boolean(runId),refetchInterval:query=>query.state.data&&!TERMINAL_RUN.has(query.state.data.status)?1500:false});
 const run=progress.data??(started.data?.id===runId?started.data:undefined);
 const failedTask=run?.tasks.find(task=>task.status==="failed");
 const snapshot=useQuery({queryKey:["snapshot",projectId,run?.snapshot_id],queryFn:({signal})=>repository.snapshot(projectId,run!.snapshot_id!,signal),enabled:Boolean(run?.snapshot_id)});
 const files=useQuery({queryKey:["acquisition-files",projectId,run?.snapshot_id],queryFn:({signal})=>repository.files(projectId,run!.snapshot_id!,{limit:12},signal),enabled:Boolean(run?.snapshot_id)});
 const summary=useQuery({queryKey:["acquisition-summary",projectId,run?.analysis_id,run?.status],queryFn:({signal})=>acquisition.summary(projectId,run!.analysis_id!,signal),enabled:Boolean(run?.analysis_id),refetchInterval:()=>run&&!TERMINAL_RUN.has(run.status)?2500:false});
 useEffect(()=>{if(run?.status==="completed"){void Promise.all([client.invalidateQueries({queryKey:["workspace-portfolio"]}),client.invalidateQueries({queryKey:["imports",projectId]}),client.invalidateQueries({queryKey:["analyses",projectId]}),client.invalidateQueries({queryKey:["project-workspace",projectId]})]);}},[run?.status,projectId,client]);
 const selection=folderSelection(folder),busy=started.isPending;
 const ready=Boolean(capabilities.data&&!project.data?.is_archived&&!busy&&(mode==="github"?verified?.verified:mode==="archive"?file:mode==="folder"?selection.selected.length:mode==="api"?document.trim():url.trim()));
 const icon=MODES.find(item=>item.id===mode)?.icon??GitBranch;const Icon=icon;
 return <section className={styles.workbench} aria-label="Project acquisition">
  <div className={styles.intro}><p>ACQUISITION / SOURCE INTELLIGENCE</p><h2>Bring your source into focus.</h2><span>Acquire once. Keep the evidence, source version and analysis together.</span></div>
  {capabilities.isError&&<ErrorState error={capabilities.error} onRetry={()=>void capabilities.refetch()}/>}
  <fieldset className={styles.modes} disabled={busy}><legend className="sr-only">Acquisition source type</legend>{MODES.map(item=><button key={item.id} type="button" aria-pressed={mode===item.id} onClick={()=>{setMode(item.id);preview.reset();started.reset();attempt.current=null;setLocalError("");const next=new URLSearchParams(params);next.set("source",item.id);router.replace(`${pathname}?${next}`,{scroll:false});}}><item.icon size={17} aria-hidden/>{item.label}</button>)}</fieldset>
  <div className={styles.intake}>
   <form onSubmit={event=>{event.preventDefault();if(ready)started.mutate();}} className={styles.form}>
    <div className={styles.sourceHeading}><Icon size={23} aria-hidden/><h3>{MODES.find(item=>item.id===mode)?.label}</h3></div>
    {(mode==="github"||mode==="website")&&<Field label={mode==="github"?"Public GitHub repository URL":"Public HTTPS website or API URL"}>{field=><Input {...field} type="url" required disabled={busy} value={url} maxLength={300} placeholder={mode==="github"?"https://github.com/owner/repository":"https://example.com"} onChange={event=>{setUrl(event.target.value);attempt.current=null;}}/>}</Field>}
    {mode==="github"&&<><Field label="Branch, tag or commit (optional)" hint="Leave empty to resolve the repository's default branch.">{field=><Input {...field} value={revision} maxLength={200} disabled={busy} onChange={event=>{setRevision(event.target.value);attempt.current=null;}}/>}</Field><details className={styles.credentials}><summary>Authorized private repository</summary><p>Use an existing project-scoped managed repository credential. Account sign-in and repository permission are separate. Actual external private access remains unverified until configured.</p><Field label="Managed repository credential reference (optional)">{field=><Input {...field} placeholder="secret:…" value={credential} disabled={busy} onChange={event=>{setCredential(event.target.value);attempt.current=null;}} maxLength={43}/>}</Field></details>
     <Button type="button" disabled={!url.trim()||preview.isPending||busy} onClick={()=>preview.mutate({url:url.trim(),ref:revision.trim(),credential:credential.trim()})}>{preview.isPending?"Validating repository…":"Validate repository"}</Button></>}
    {mode==="archive"&&<Field label="Source archive" hint="ZIP, TAR or TAR.GZ. Actual content and decompressed sizes are validated by the worker; a filename is not proof of safety.">{field=><input {...field} type="file" accept=".zip,.tar,.gz,.tgz,application/zip,application/gzip,application/x-tar" disabled={busy} onChange={event=>{setFile(event.target.files?.[0]??null);attempt.current=null;}}/>}</Field>}
    {mode==="folder"&&<Field label="Select local project folder" hint="Only the files you explicitly select can be uploaded. No server-side filesystem path is accepted. Supported browsers expose folder selection; ZIP remains available everywhere.">{field=><input {...field} type="file" multiple {...{webkitdirectory:"",directory:""}} disabled={busy} onChange={event=>{setFolder(Array.from(event.target.files??[]));attempt.current=null;}}/>}</Field>}
    {mode==="api"&&<><Field label="OpenAPI or Swagger JSON / YAML" hint="OpenAPI 3.0/3.1 or Swagger 2.0. No API operation or external reference is executed.">{field=><Textarea {...field} value={document} disabled={busy} onChange={event=>{setDocument(event.target.value);attempt.current=null;}} rows={7} maxLength={524288} spellCheck={false}/>}</Field><Field label="Choose API specification file">{field=><input {...field} type="file" accept=".json,.yaml,.yml" disabled={busy} onChange={event=>{const selected=event.target.files?.[0];if(selected)void readSpecification(selected);}}/>}</Field></>}
    {mode==="website"&&<p className={styles.constraint}>Public HTML or API metadata can describe a deployed surface. It does not expose private server source. HTTPS only; no redirects, private networks, query parameters, linked-asset crawling or API test execution.</p>}
    <div className={styles.submit}><Button type="submit" variant="primary" disabled={!ready}>{busy?mode==="folder"?"Preparing and uploading selected files…":"Submitting source…":mode==="github"?"Acquire verified commit":mode==="website"?"Acquire public metadata":"Acquire and analyze"}<ArrowUpRight size={16} aria-hidden/></Button><span>Static analysis · no project code executed</span></div>
    {(preview.error||started.error||localError)&&<div role="alert" className={styles.error}>{localError||(started.error??preview.error)?.message}</div>}
   </form>
   <aside className={styles.contract} aria-label="Acquisition preview"><span className={styles.eyebrow}>DESTINATION</span><h3>{project.data?.name??"Loading authorized project…"}</h3>
    {project.data?.is_archived&&<Notice tone="warning">Restore this archived project before acquiring source.</Notice>}
    {verified?<><p className={styles.verified}><Check size={16} aria-hidden/>Repository and revision verified</p><strong>{verified.repository?.full_name}</strong><code>{verified.commit_sha}</code><dl><div><dt>Revision</dt><dd>{verified.ref}</dd></div><div><dt>Visibility</dt><dd>{verified.repository?.visibility??"Unknown"}</dd></div><div><dt>GitHub reported size</dt><dd>{verified.repository?.size_kb!==undefined?`${verified.repository.size_kb} KB`:"Unknown"}</dd></div></dl>{Boolean(verified.matching_versions?.length)&&<p>Already acquired in this project. Identical source content can reuse its immutable version.</p>}<p>{verified.note}</p></>:
     mode==="archive"&&file?<><strong>{file.name}</strong><p>{formatBytes(file.size)} selected · server validation pending</p></>:
     mode==="folder"&&folder.length?<><strong>{selection.selected.length} selected files</strong><p>{formatBytes(selection.bytes)} · {selection.excluded} excluded by the common dependency/cache filter. Server policies apply independently.</p><ul className={styles.selectedFiles}>{selection.selected.slice(0,8).map((item,index)=><li key={index}>{item.webkitRelativePath||item.name}</li>)}</ul></>:
     <div className={styles.emptyPreview}><Icon size={52} aria-hidden/><p>{mode==="github"?"Validate the repository to reveal its verified revision. File counts remain unknown until acquisition.":mode==="website"?"A public observation is separate from repository source. Network policy is enforced before the worker connects.":mode==="api"?"The specification becomes an immutable source document, with declared endpoints and explicit coverage limits.":"Select source to inspect its actual size and destination."}</p></div>}
    <footer>{capabilities.data?`Up to ${capabilities.data.limits.files.toLocaleString()} inventoried files · ${formatBytes(capabilities.data.limits.archive_bytes)} archive upload limit` :"Loading this installation's source limits…"}</footer>
   </aside>
  </div>
  {runId&&<section ref={progressRef} className={styles.processing} aria-label="Source acquisition progress" style={{scrollMarginTop:120}}>
   <div className={styles.progressHeading} aria-live="polite" aria-atomic="true"><div><p className={styles.eyebrow}>PERSISTED PROCESSING STATE</p><h3>{run?.status==="completed"?"Source intelligence is ready":run?.status==="failed"?"Acquisition needs attention":run?.status==="cancelled"?"Acquisition cancelled":"From source to shared intelligence"}</h3></div><StatusBadge status={run?.status}/></div>
   {progress.isError&&<ErrorState error={progress.error} onRetry={()=>void progress.refetch()}/>}
   {run&&<><div className={styles.stages} role="list" aria-label="Analysis workflow stages">{Object.entries(STAGES).map(([key,label])=>{const task=run.tasks.find(item=>item.key===key);if(!task)return null;return <div key={key} role="listitem" data-state={task.status}><span className={styles.stageDot} aria-hidden>{task.status==="succeeded"?<Check size={13}/>:null}</span><div><strong>{label}</strong><span>{humanize(task.status)}{task.attempt_count>1?` · attempt ${task.attempt_count}`:""}</span></div></div>;})}</div>
    <div className={styles.runActions}><Link href={`/projects/${projectId}/workflows/${run.id}`}>Inspect recorded workflow <ArrowUpRight size={14} aria-hidden/></Link>{!TERMINAL_RUN.has(run.status)&&run.status!=="cancelling"&&<Button onClick={()=>setAction("cancel")}><Square size={14} aria-hidden/>Cancel acquisition</Button>}{["failed","cancelled"].includes(run.status)&&<Button onClick={()=>setAction("resume")}><RotateCcw size={14} aria-hidden/>Retry acquisition</Button>}{run.status==="completed"&&run.snapshot_id&&<Button onClick={()=>setAction("reanalyze")}><RotateCcw size={14} aria-hidden/>Reanalyze this source version</Button>}</div>
    {(failedTask?.error_message||run.error_message)&&<Notice tone="warning" title="Recorded acquisition error">{failedTask?.error_message??run.error_message}{failedTask?.error_code&&<code> · {failedTask.error_code}</code>}</Notice>}
    {run.reused_snapshot&&<Notice>Identical analyzable source reused an existing immutable version. Compatible analysis steps may be cached; this is not a second source version.</Notice>}
   </>}
   {snapshot.data&&<div className={styles.inventory}><div><h4>Immutable source inventory</h4><p>{snapshot.data.file_count} files · {formatBytes(snapshot.data.total_bytes)} stored source</p><code>{snapshot.data.manifest_sha256.slice(0,16)}</code><ul>{Object.entries(snapshot.data.languages).map(([language,count])=><li key={language}><span>{language}</span><strong>{count}</strong></li>)}</ul>{Object.keys(snapshot.data.skipped).length>0&&<p>Withheld/skipped: {Object.entries(snapshot.data.skipped).map(([reason,count])=>`${reason}: ${count}`).join(" · ")}</p>}</div><SourcePreview entry={{project:{id:projectId,name:project.data?.name??"Current project"},source:snapshot.data,preview:files.data?.items??[]}}/></div>}
   {summary.isError&&<ErrorState error={summary.error} onRetry={()=>void summary.refetch()}/>}
   {summary.data&&<AnalysisCompletion summary={summary.data} completed={run?.status==="completed"} projectId={projectId}/>}
  </section>}
  {action&&run&&<ConfirmDialog open onClose={()=>setAction(null)} title={action==="cancel"?"Cancel source acquisition?":action==="reanalyze"?"Reanalyze this source version?":"Retry source acquisition?"} confirmLabel={action==="cancel"?"Cancel acquisition":action==="reanalyze"?"Reanalyze source":"Retry acquisition"} tone={action==="cancel"?"danger":"primary"} onConfirm={async()=>{if(action==="cancel")await acquisition.cancel(projectId,run.id);else if(action==="reanalyze"&&run.snapshot_id){const nextRun=await acquisition.reanalyze(projectId,run.snapshot_id,crypto.randomUUID());const next=new URLSearchParams(params);next.set("import",nextRun.id);router.replace(`${pathname}?${next}`,{scroll:false});}else await runs.resume(projectId,run.id);await client.invalidateQueries({queryKey:["acquisition-run",session?.userId,projectId,run.id]});}}><p>{action==="cancel"?"The worker will stop at a cancellation checkpoint. A bounded network request may finish first. Existing immutable versions remain available.":action==="reanalyze"?"Use this immutable source version with the current analysis engine. Compatible saved results may be reused. This does not create another source version.":"The existing workflow will resume eligible work and reuse compatible persisted steps. Previous source evidence is retained."}</p></ConfirmDialog>}
 </section>;
}

function AnalysisCompletion({summary,completed,projectId}:{summary:AcquisitionSummary;completed:boolean;projectId:string}){
 return <div className={styles.completion} aria-label="Acquisition analysis results"><div className={styles.completionTitle}><h4>{completed?"A source map you can inspect":"Partial analysis · workflow not complete"}</h4><span>{summary.analysis.analyzer_version}</span></div><p>{summary.source_scope}</p><dl className={styles.results}><div><dt>Files parsed</dt><dd>{summary.overview.analyzed_files??"Pending"}</dd></div><div><dt>Symbols extracted</dt><dd>{summary.coverage.symbols_extracted??"Pending"}</dd></div><div><dt>Graph relationships stored</dt><dd>{summary.graph.edges??"Pending"}</dd></div></dl>
  {summary.technology_stack.length>0&&<section><h5>Technology evidence</h5><ul className={styles.technologies}>{summary.technology_stack.map(item=><li key={item.name}><strong>{item.name}</strong><span>{item.basis}</span>{item.evidence.slice(0,2).map((evidence,i)=><code key={i}>{evidence.path}{evidence.line?`:${evidence.line}`:""} · {evidence.via}</code>)}</li>)}</ul></section>}
  <details className={styles.diagnostics}><summary>Parser coverage and analysis limitations</summary><p>{summary.coverage.note??summary.note}</p>{summary.coverage.by_support&&<p>{Object.entries(summary.coverage.by_support).map(([support,count])=>`${humanize(support)}: ${count}`).join(" · ")}</p>}{Object.keys(summary.unknowns.inventory_only_languages??{}).length>0&&<p>Inventory only: {Object.entries(summary.unknowns.inventory_only_languages??{}).map(([language,count])=>`${language}: ${count}`).join(" · ")}</p>}{summary.coverage.diagnostics?.map((diagnostic,i)=><p key={i}><code>{diagnostic.path}</code> · {diagnostic.error}</p>)}<p>{summary.unknowns.not_analyzed}</p></details>
  {completed&&<div className={styles.next}><ButtonLink href={`/projects/${projectId}/understand?version=${summary.snapshot.id}`} variant="primary">Open source Observatory<ArrowUpRight size={16} aria-hidden/></ButtonLink><ButtonLink href={`/projects/${projectId}/xray?analysis=${summary.analysis.id}`}>Inspect source relationships</ButtonLink><ButtonLink href="/">Return to your projects</ButtonLink></div>}
 </div>;
}
