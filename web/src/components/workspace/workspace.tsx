"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Archive, Clock3, FolderPlus, GitBranch, Pencil, Search, Sparkles, RotateCcw } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";
import dynamic from "next/dynamic";
import { useRole, useSession, useWorkspace } from "@/components/providers";
import { ProjectOnboarding } from "@/components/project-onboarding";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/form";
import { Button, ButtonLink } from "@/components/ui/primitives";
import { ErrorState, LoadingBlock } from "@/components/ui/states";
import { platform } from "@/lib/api/endpoints";
import { analysisLabels, type EntryClassification, type PortfolioFilters, type WorkspaceEntry, workspaceApi } from "@/lib/api/workspace";
import { relativeTime } from "@/lib/format";
import { usePreference } from "@/lib/storage";
import { SourcePreview } from "./source-preview";
import {setAcquisitionDraft,type SourceMode} from "@/lib/api/acquisition";
import styles from "./workspace.module.css";

const Copilot=dynamic(()=>import("@/components/copilot").then(module=>module.Copilot),{loading:()=> <LoadingBlock label="Loading project guide"/>});
const ProjectEvidence=dynamic(()=>import("@/components/project-evidence").then(module=>module.ProjectEvidence),{loading:()=> <LoadingBlock label="Loading project evidence"/>});
const ArchiveUpload=dynamic(()=>import("@/components/archive-upload").then(module=>module.ArchiveUpload),{loading:()=> <LoadingBlock label="Loading archive tools"/>});
const validStates=["all","needs_source","pending_analysis","queued","running","ready","failed","cancelled","cancelling","waiting_approval"];

export function Workspace({libraryOnly=false}:{libraryOnly?:boolean}) {
  const {current,loading,error,refetch}=useWorkspace();
  const {session}=useSession();
  const {isAdmin}=useRole();
  const search=useSearchParams();
  const pathname=usePathname();
  const router=useRouter();
  const client=useQueryClient();
  const [last,remember]=usePreference("bs.project");
  const [guide,setGuide]=useState(false);
  const [question,setQuestion]=useState("");
  const [evidenceOpen,setEvidenceOpen]=useState(false);
  const [archiveOpen,setArchiveOpen]=useState(false);
  const [manage,setManage]=useState<WorkspaceEntry|null>(null);
  const params:PortfolioFilters={q:(search.get("q")??"").slice(0,200),state:validStates.includes(search.get("state")??"")?search.get("state")??"all":"all",language:(search.get("language")??"").slice(0,30),archived:["active","archived","all"].includes(search.get("archived")??"")?search.get("archived")??"active":"active",sort:["activity","updated","name","recent"].includes(search.get("sort")??"")?search.get("sort")??"activity":"activity",offset:Math.min(100000,Math.max(0,Math.floor(Number(search.get("offset")))||0)),limit:12};
  const data=useQuery({
    queryKey:["workspace-portfolio",session?.userId,current?.organization.id,params],
    queryFn:({signal})=>workspaceApi.portfolio(current!.organization.id,params,signal),
    enabled:Boolean(current),
    refetchInterval:query=>(query.state.data?.summary.running??0)+(query.state.data?.summary.queued??0)>0?20000:false,
  });
  function update(changes:Partial<PortfolioFilters>) {
    const next={...params,...changes};
    const url=new URLSearchParams();
    for(const [key,value] of Object.entries(next))if(value!==""&&key!=="limit")url.set(key,String(value));
    router.replace(`${pathname}?${url}`,{scroll:false});
  }
  if(loading)return <WorkspaceSkeleton libraryOnly={libraryOnly}/>;
  if(error)return <ErrorState error={error} onRetry={refetch}/>;
  if(!current)return <section className={styles.empty}><h1>Your workspace starts here</h1><p>Create or select a local workspace to organize your projects.</p><ButtonLink href="/settings" variant="primary">Create a workspace</ButtonLink></section>;
  const page=data.data;
  const seenProjects = new Set<string>();
  const choices = [...(page?.recent ?? []), ...(page?.items ?? [])].filter(entry => {
    const { id, is_archived } = entry.project;
    if (is_archived || seenProjects.has(id)) return false;
    seenProjects.add(id);
    return true;
  });
  const featured = choices.find(entry => entry.project.id === last)
    ?? choices.find(entry => entry.recent)
    ?? choices.find(entry => entry.analysis_state === "ready")
    ?? choices[0];
  const invalidate=async()=>{
    await Promise.all([client.invalidateQueries({queryKey:["workspace-portfolio"]}),client.invalidateQueries({queryKey:["projects"]}),client.invalidateQueries({queryKey:["project"]})]);
  };
  return <div className={styles.workspace} data-library={libraryOnly || undefined}>
    <header className={styles.heading}>
      <div><p className={styles.context}>{current.organization.name}</p><h1>{libraryOnly?"Projects":"Your projects, in focus."}</h1>
        <p>{libraryOnly && page ? `${page.total} matching ${page.total===1?"project":"projects"}` : "Open a project, trace its source, and review the evidence."}</p></div>
      <ButtonLink href="/projects/new" variant="primary"><FolderPlus size={17} aria-hidden/>New project</ButtonLink>
    </header>
    {data.isPending&&<div role="status" className={styles.loadingBody}><span className="sr-only">Loading your authorized projects…</span>{!libraryOnly&&<div className={styles.resumeSkeleton} aria-hidden/>}<div className={styles.librarySkeleton} aria-hidden/></div>}
    {data.isError&&<ErrorState error={data.error} onRetry={()=>void data.refetch()}/>}
    {page&&<>
      {!libraryOnly&&featured&&<section className={styles.resume} aria-label="Continue working">
        <div className={styles.resumeCopy}><div className={styles.resumeHeader}><p className={styles.context}>{featured.recent?"Continue working":"In your workspace"}</p>
          {choices.length>1&&<label className={styles.focusPicker}>Working in<select value={featured.project.id} onChange={e=>remember(e.target.value)}>{choices.map(entry=><option key={entry.project.id} value={entry.project.id}>{entry.project.name}</option>)}</select></label>}
          </div><h2>{featured.project.name}</h2>{featured.project.description && <p className={styles.description}>{featured.project.description}</p>}
          <div className={styles.meta}><State entry={featured}/><span>{featured.source?`${featured.source.file_count} source files`:"Source not imported"}</span></div>
          <p className={styles.version}><GitBranch size={15} aria-hidden/>{featured.source?`Latest source · ${featured.source.ref??featured.source.source_type} · ${(featured.source.commit_sha??featured.source.manifest_sha256).slice(0,12)}`:"No source version yet"}</p>
          {featured.recent?.tool==="understand"&&featured.recent.version_id&&featured.recent.version_id!==featured.source?.id&&<p className={styles.small}>Resume opens your saved earlier source version.</p>}
          {featured.recent&&<p className={styles.small}><Clock3 size={14} aria-hidden/>Opened {relativeTime(featured.recent.last_opened_at)} · {featured.recent.tool}</p>}
          <div className={styles.actions}><ButtonLink variant="primary" href={featured.recent?.href??`/projects/${featured.project.id}/${featured.source&&featured.analysis_id?"understand":"repository"}`}>{featured.recent?"Resume work":featured.analysis_id?"Understand source":"Bring your source"}<ArrowUpRight size={16} aria-hidden/></ButtonLink>
            <Button onClick={()=>setGuide(!guide)} aria-expanded={guide}><Sparkles size={16} aria-hidden/>Project guide</Button></div>
        </div><Link className={styles.mapLink} data-has-source={Boolean(featured.source && featured.preview.length)} href={`/projects/${featured.project.id}/${featured.analysis_id?"understand":"repository"}`} aria-label={`Explore source of ${featured.project.name}`}><SourcePreview entry={featured}/><span>{featured.source?"Source inventory · bounded directory sample":"Add source to reveal its structure"}</span></Link>
      </section>}
      {!libraryOnly && !featured && (page.summary.total??0)===0 && <section className={styles.firstProject} aria-labelledby="first-project-title">
        <div><FolderPlus size={24} aria-hidden/><h2 id="first-project-title">Start with a project</h2><p>Bring in a repository, archive, or API specification to explore its source and test how it works.</p></div>
        <ButtonLink href="/projects/new" variant="primary">Create your first project<ArrowUpRight size={16} aria-hidden/></ButtonLink>
      </section>}
      {!libraryOnly && <UniversalEntry organization={current.organization.id} project={featured?.project.id} onIntent={text=>{setQuestion(text);setGuide(true);}}/>}
      {guide&&featured&&<section className={styles.guide} aria-label="Contextual project guide"><div className={styles.sectionTitle}><h2>Ask about {featured.project.name}</h2><Button onClick={()=>setGuide(false)}>Close guide</Button></div><Copilot key={`${featured.project.id}:${question}`} projectId={featured.project.id} page="home" initialQuestion={question} suggestions={["Explain this project's architecture","Where should I start reading the code?","What should I review next?"]}/></section>}
      {!libraryOnly&&featured&&<div className={styles.supporting}><details onToggle={event=>setEvidenceOpen(event.currentTarget.open)}><summary>Inspect project evidence</summary>{evidenceOpen&&<ProjectEvidence key={featured.project.id} projectId={featured.project.id}/>}</details><details onToggle={event=>setArchiveOpen(event.currentTarget.open)}><summary>Attach a repository archive</summary>{archiveOpen&&<ArchiveUpload key={featured.project.id} projectId={featured.project.id}/>}</details></div>}
      {!libraryOnly&&page.recent.length>0&&<nav className={styles.recent} aria-label="Recently opened projects"><span>Recently opened</span>{page.recent.slice(0,4).map(entry=><Link key={entry.project.id} href={entry.recent!.href}>{entry.project.name}<ArrowUpRight size={13} aria-hidden/></Link>)}</nav>}
      {page.attention.length>0&&<section className={styles.attention} aria-label="Projects needing attention">{page.attention.map(entry=><div key={entry.project.id}><span><strong>{entry.project.name}</strong> · {analysisLabels[entry.analysis_state]??entry.analysis_state}</span><Link href={entry.run?`/projects/${entry.project.id}/workflows/${entry.run.id}`:`/projects/${entry.project.id}/repository`}>Review task <ArrowUpRight size={14} aria-hidden/></Link></div>)}</section>}
      {(libraryOnly || (page.summary.total??page.total)>0) && <section aria-label="My projects" className={styles.library}>
        <div className={styles.sectionTitle}><h2>{libraryOnly?"All projects":"My projects"}</h2><span className={styles.small}>{page.total} matching {page.total===1?"project":"projects"}{data.isFetching?" · Updating…":""}</span></div>
        <form className={styles.filters} key={`${params.q}:${params.language}`} onSubmit={event=>{event.preventDefault();const fields=new FormData(event.currentTarget);update({q:String(fields.get("q")??""),language:String(fields.get("language")??""),offset:0});}}>
          <label className={styles.search}><Search size={17} aria-hidden/><span className="sr-only">Search projects</span><input name="q" defaultValue={params.q} maxLength={200} placeholder="Search names or descriptions"/></label>
          <label><span>Language</span><input name="language" defaultValue={params.language} maxLength={30} placeholder="Any language"/></label><button type="submit" className={styles.filterButton}>Search</button>
          <label><span>Analysis</span><select aria-label="Analysis status" value={params.state} onChange={event=>update({state:event.target.value,offset:0})}><option value="all">All analysis states</option>{validStates.filter(s=>s!=="all").map(s=><option key={s} value={s}>{analysisLabels[s]??s}</option>)}</select></label>
          <label><span>Sort</span><select aria-label="Sort projects" value={params.sort} onChange={event=>update({sort:event.target.value,offset:0})}><option value="activity">Recent activity</option><option value="updated">Recently updated</option><option value="recent">Recently opened</option><option value="name">Alphabetical</option></select></label>
          <label><span>Collection</span><select aria-label="Project collection" value={params.archived} onChange={event=>update({archived:event.target.value,offset:0})}><option value="active">Active projects</option><option value="archived">Archived projects</option><option value="all">All projects</option></select></label>
        </form>
        {page.items.length===0?<div className={styles.empty}><FolderPlus size={32} aria-hidden/><h3>{(page.summary.total??0)===0&&!params.q?"Create a place for your work":"No projects match these filters"}</h3><p>{(page.summary.total??0)===0?"Start with a project shell, then use the existing repository or archive tools. No analysis has run yet.":"Try a different project name, language or analysis state."}</p>{params.q||params.state!=="all"||params.language?<Button onClick={()=>update({q:"",language:"",state:"all",offset:0})}>Clear filters</Button>:<ButtonLink href="/projects/new" variant="primary">Create your first project</ButtonLink>}</div>:<div className={styles.rows}>{page.items.map(entry=><article key={entry.project.id} className={styles.projectRow}>
          <Link className={styles.projectIdentity} href={`/projects/${entry.project.id}`}><span className={styles.projectGlyph}>{entry.project.name.slice(0,1).toUpperCase()}</span><div><h3>{entry.project.name}</h3><p>{entry.project.description||"No description supplied."}</p><State entry={entry}/></div></Link>
          <Link className={styles.rowPreview} href={`/projects/${entry.project.id}/${entry.analysis_id?"understand":"repository"}`} aria-label={`Source preview for ${entry.project.name}`}><SourcePreview entry={entry} compact/></Link>
          <div className={styles.rowMetadata}><span>{entry.source?Object.keys(entry.source.languages).join(", ")||"Languages unknown":"Languages unknown"}</span><span>{entry.source?`${entry.source.file_count} files · ${entry.source.source_type}`:"No source version"}</span><span>Updated {relativeTime(entry.project.updated_at)}</span></div>
          <div className={styles.rowActions}><ButtonLink href={`/projects/${entry.project.id}`} variant="ghost">Open<ArrowUpRight size={16} aria-hidden/></ButtonLink>{isAdmin&&<Button variant="ghost" aria-label={`Manage ${entry.project.name}`} onClick={()=>setManage(entry)}><Pencil size={16} aria-hidden/></Button>}</div>
        </article>)}</div>}
        {(page.total>page.limit||page.offset>0)&&<nav className={styles.pagination} aria-label="Project pages"><Button disabled={page.offset===0} onClick={()=>update({offset:Math.max(0,page.offset-page.limit)})}>Previous</Button><span>{Math.min(page.total,page.offset+1)}–{Math.min(page.total,page.offset+page.items.length)} of {page.total}</span><Button disabled={page.offset+page.limit>=page.total} onClick={()=>update({offset:page.offset+page.limit})}>Next</Button></nav>}
      </section>}
      {!libraryOnly&&featured&&<div className={styles.bottom}><section><h2>Recent changes</h2>{page.activity.length?page.activity.map((activity,i)=><Link key={`${activity.project_id}:${i}`} href={`/projects/${activity.project_id}`}><span>{activity.project_name}<small>{activity.action.replaceAll("."," ")}</small></span><time>{relativeTime(activity.created_at)}</time></Link>):<p>No project activity recorded yet.</p>}</section><ProjectOnboarding projectId={featured.project.id}/></div>}
      <footer className={styles.footer}><span>Source facts and recorded activity. AI runs only when you ask.</span><Link href="/overview">Open operational dashboard <ArrowUpRight size={14} aria-hidden/></Link></footer>
    </>}
    {manage&&<ManageProject key={manage.project.id} entry={manage} onClose={()=>setManage(null)} onSaved={invalidate}/>}
  </div>;
}

function State({entry}:{entry:WorkspaceEntry}) {return <span className={styles.state} data-state={entry.project.is_archived?"archived":entry.analysis_state}><i aria-hidden/>{entry.project.is_archived?"Archived":analysisLabels[entry.analysis_state]??entry.analysis_state}</span>;}

function WorkspaceSkeleton({libraryOnly}:{libraryOnly:boolean}) {
  return <div className={styles.workspace} role="status"><span className="sr-only">Loading workspace…</span><div className={styles.headingSkeleton} aria-hidden/>{!libraryOnly&&<><div className={styles.inputSkeleton} aria-hidden/><div className={styles.resumeSkeleton} aria-hidden/></>}<div className={styles.librarySkeleton} aria-hidden/></div>;
}

function UniversalEntry({organization,project,onIntent}:{organization:string;project?:string;onIntent:(text:string)=>void}) {
  const {session}=useSession();
  const router=useRouter();
  const [result,setResult]=useState<EntryClassification|null>(null),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  const [input,setInput]=useState("");
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();setError("");setResult(null);setBusy(true);
    const text=String(new FormData(event.currentTarget).get("entry")??"");setInput(text);
    try {const classified=await workspaceApi.classify(organization,text);setResult(classified);if(classified.kind==="intent"&&project)onIntent(text);}
    catch(e){setError(e instanceof Error?e.message:"Could not classify the input. Try again.");}finally{setBusy(false);}
  }
  return <section className={styles.universal} aria-label="Universal project input"><form onSubmit={submit}><label htmlFor="project-entry">What would you like to work on?</label><div><textarea id="project-entry" name="entry" required maxLength={12000} rows={1} placeholder="Paste a repository, website or API URL, an OpenAPI JSON document, or describe your next step"/><button disabled={busy}>{busy?"Checking input…":"Continue"}<ArrowUpRight size={16} aria-hidden/></button></div></form>
    {error&&<p role="alert">{error}</p>}{result&&<div className={styles.entryResult} role="status"><strong>{({github:"GitHub repository",website:"Website URL",api_url:"API URL",api_specification:"API specification",intent:"Project intention"} as Record<string,string>)[result.kind]}</strong>
      {result.duplicates.length>0?<><p>This repository already appears in this workspace.</p>{result.duplicates.map(p=><Link key={p.id} href={`/projects/${p.id}`}>Open {p.name}{p.archived?" (archived)":""}<ArrowUpRight size={14} aria-hidden/></Link>)}</>:<p>{result.kind==="github"?"Open the existing repository tools in a project to import this source.":result.kind==="intent"?project?"Your question is ready in the project guide. Review it, then choose Ask Copilot.":"Create a project to give the guide its context.":"Recognized without fetching. Review supported public metadata or an API specification in the acquisition workspace. Private server implementation remains unavailable."}</p>}
      {project&&result.kind!=="intent"&&<Button onClick={()=>{if(!session?.userId)return;const mode:SourceMode=result.kind==="github"?"github":result.kind==="api_specification"?"api":"website";setAcquisitionDraft(session!.userId!,project,mode,input);router.push(`/projects/${project}/repository?source=${mode}`);}}>Acquire this source<ArrowUpRight size={14} aria-hidden/></Button>}<Link href="/projects/new">Create a project shell<ArrowUpRight size={14} aria-hidden/></Link>
    </div>}
  </section>;
}

function ManageProject({entry,onClose,onSaved}:{entry:WorkspaceEntry;onClose:()=>void;onSaved:()=>Promise<void>}) {
  const [action,setAction]=useState<"edit"|"archive"|"restore">(entry.project.is_archived?"restore":"edit"),[name,setName]=useState(entry.project.name),[description,setDescription]=useState(entry.project.description??"");
  return <ConfirmDialog open onClose={onClose} title={`Manage ${entry.project.name}`} confirmLabel={action==="edit"?"Save project":action==="archive"?"Archive project":"Restore project"} tone={action==="archive"?"danger":"primary"} canConfirm={action!=="edit"||Boolean(name.trim())} onConfirm={async()=>{
    if(action==="edit")await platform.updateProject(entry.project.id,{name:name.trim(),description});else if(action==="archive")await platform.archiveProject(entry.project.id);else await workspaceApi.restore(entry.project.id);
    await onSaved();
  }}><div className={styles.manage}>
    {!entry.project.is_archived&&<><Field label="Project name">{field=><Input {...field} value={name} onChange={e=>setName(e.target.value)} maxLength={200} required/>}</Field><Field label="Description">{field=><Textarea {...field} value={description} onChange={e=>setDescription(e.target.value)} maxLength={2000}/>}</Field><label className={styles.archiveChoice}><input type="checkbox" checked={action==="archive"} onChange={e=>setAction(e.target.checked?"archive":"edit")}/><Archive size={16} aria-hidden/>Archive this project instead</label></>}
    {entry.project.is_archived&&<p className={styles.archiveChoice}><RotateCcw size={16} aria-hidden/>This project is archived. Confirm below to restore it.</p>}
    <p>{action==="archive"?"Archiving hides this project from the active library. Source, runs and audit history are retained. Running jobs are not cancelled. You can restore it later.":action==="restore"?"Restore this retained project to the active library with its existing source, runs and ownership.":"Only the supplied project name and description will change. Ownership and analysis state remain server-controlled."}</p>
  </div></ConfirmDialog>;
}
