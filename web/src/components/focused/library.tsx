"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Search } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, useRef } from "react";
import { useSession, useWorkspace } from "@/components/providers";
import { platform } from "@/lib/api/endpoints";
import { analysisLabels, workspaceApi, type WorkspaceEntry } from "@/lib/api/workspace";

function destination(entry:WorkspaceEntry) {
  const id=encodeURIComponent(entry.project.id);
  if(entry.run && !entry.analysis_id && ["queued","running","cancelling","waiting_approval","failed","cancelled"].includes(entry.analysis_state))
    return "/import?"+new URLSearchParams({project:entry.project.id,run:entry.run.id});
  if(!entry.source) return "/import?project="+id;
  if(!entry.analysis_id) return "/projects/"+id+"/repository";
  const params=new URLSearchParams({version:entry.source.id,analysis:entry.analysis_id});
  return "/projects/"+id+"/guide?"+params;
}

function StartWorkspace() {
  const client=useQueryClient();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState(false);
  const lock=useRef(false);
  return <form className="fc-start" onSubmit={async e=>{
    e.preventDefault();
    const name=String(new FormData(e.currentTarget).get("workspace")??"").trim();
    if(!name||lock.current)return;
    lock.current=true; setBusy(true); setError(false);
    try{
      await platform.createOrganization({name});
      await client.invalidateQueries({queryKey:["organizations"]});
    } catch {setError(true);}
    finally{lock.current=false;setBusy(false);}
  }}>
    <h2>Create your first workspace</h2>
    <p className="fc-muted">Keep your projects and source versions together.</p>
    <label>Workspace name<input name="workspace" defaultValue="My workspace" required maxLength={80} pattern=".*\\S.*"/></label>
    <button className="fc-primary" disabled={busy}>{busy?"Creating…":"Create workspace"}</button>
    {error&&<p role="alert">Couldn’t create the workspace. Check your connection and try again.</p>}
  </form>;
}

export function Library() {
  const {session}=useSession();
  const {current,loading,error,refetch,memberships,setCurrent}=useWorkspace();
  const search=useSearchParams();
  const router=useRouter();
  const path=usePathname();
  const filter={q:(search.get("q")??"").slice(0,200),offset:Math.min(100000,Math.max(0,parseInt(search.get("offset")??"0",10)||0))};
  function setFilter(next:typeof filter){
    const params=new URLSearchParams();
    if(next.q)params.set("q",next.q);
    if(next.offset)params.set("offset",String(next.offset));
    router.replace(path+(params.size?"?"+params:""),{scroll:false});
  }
  const org=current?.organization.id;
  const data=useQuery({
    queryKey:["workspace-portfolio",session?.userId,org,"guide",filter],
    queryFn:({signal})=>workspaceApi.portfolio(org!,{...filter,state:"all",language:"",archived:"active",sort:"activity",limit:12},signal),
    enabled:!!org,
    refetchInterval:q=>q.state.data?.items.some(e=>["queued","running","pending_analysis"].includes(e.analysis_state))?10000:false
  });
  const items=data.data?.items??[];
  return <section className="fc-library">
    <div className="fc-eyebrow">{current?.organization.name??"Workspace"}</div>
    <div className="fc-between"><h1>My projects</h1>
      {org&&<Link className="fc-primary" href="/import">Import project <ArrowUpRight aria-hidden size={17}/></Link>}
    </div>
    {loading?<p role="status">Opening workspace…</p>:error?<button className="fc-secondary" onClick={refetch}>Retry workspace</button>:!org?<StartWorkspace/>:<>
      <div className="fc-filters"><form onSubmit={e=>{e.preventDefault();setFilter({q:String(new FormData(e.currentTarget).get("q")).trim(),offset:0});}}>
        <input type="search" key={filter.q} defaultValue={filter.q} name="q" aria-label="Search projects" placeholder="Search projects" maxLength={200} onChange={e=>{if(!e.target.value)setFilter({q:"",offset:0});}}/>
        <button aria-label="Search"><Search size={18}/></button>
      </form>
      {memberships.length>1&&<select value={org} aria-label="Workspace" onChange={e=>{setCurrent(e.target.value);setFilter({...filter,offset:0});}}>
        {memberships.map(m=><option key={m.organization.id} value={m.organization.id}>{m.organization.name}</option>)}
      </select>}</div>
      {data.isPending?<p role="status">Loading projects…</p>:data.isError?<button className="fc-secondary" onClick={()=>data.refetch()}>Retry loading projects</button>:
        !items.length?<p className="fc-muted">{filter.q?"No matching projects.":"Import your first project to explore its purpose, features and architecture."}</p>:
        <ul>{items.map(entry=><li key={entry.project.id}>
          <Link href={destination(entry)}>
            <div><h2>{entry.project.name}</h2><span className="fc-muted">{entry.source?.commit_sha?.slice(0,8)??entry.source?.source_type} {analysisLabels[entry.analysis_state]??entry.analysis_state}</span></div>
            <span>{entry.source&&entry.analysis_id?(entry.recent?.version_id===entry.source.id?"Resume":"Understand"):"View source options"} ↗</span>
          </Link>
        </li>)}</ul>}
      <div className="fc-between">{filter.offset>0&&<button className="fc-secondary" onClick={()=>setFilter({...filter,offset:filter.offset-12})}>Previous</button>}
      {(data.data?.total??0)>filter.offset+12&&<button className="fc-secondary" onClick={()=>setFilter({...filter,offset:filter.offset+12})}>Next projects</button>}</div>
    </>}
  </section>;
}
