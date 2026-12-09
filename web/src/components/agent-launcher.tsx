"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import Link from "next/link";
import { agents, delivery, quality, recovery, repository } from "@/lib/api/endpoints";
import type { AgentDefinition, Json } from "@/lib/api/types";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Button, Notice } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";

const CONTEXT: Record<string, {field:string;label:string;page:string}> = {
  repository_analyst:{field:"analysis_id",label:"Repository analysis",page:"repository"},
  quality_analyst:{field:"quality_run_id",label:"Quality run",page:"quality"},
  root_cause_analyst:{field:"case_id",label:"Recovery case",page:"recovery"},
  repair_planner:{field:"case_id",label:"Recovery case",page:"recovery"},
  release_analyst:{field:"case_id",label:"Delivery case",page:"delivery"},
};
const SUPPORTED = new Set([...Object.keys(CONTEXT),"requirements_analyst","architecture_analyst","engineering_planner"]);

export function AgentLauncher({projectId, catalog}:{projectId:string;catalog:AgentDefinition[]}) {
  const [agentId,setAgentId] = useState("repository_analyst");
  const choices = catalog.filter(a => SUPPORTED.has(a.agent_id));
  const selected = choices.find(a => a.agent_id === agentId) ?? choices[0];
  return <div className="space-y-4">
    <Field label="Choose an agent">{props => <Select {...props} value={selected?.agent_id ?? ""} onChange={e => setAgentId(e.target.value)}>
      {choices.map(a => <option key={`${a.agent_id}/${a.version}`} value={a.agent_id}>{a.agent_id.replaceAll("_"," ")} · v{a.version}</option>)}
    </Select>}</Field>
    {selected ? <LaunchForm key={`${projectId}/${selected.agent_id}/${selected.version}`} projectId={projectId} agent={selected} /> : <Notice tone="info">No supported agent definitions are available.</Notice>}
  </div>;
}

function LaunchForm({projectId,agent}:{projectId:string;agent:AgentDefinition}) {
  const router=useRouter();
  const [resource,setResource]=useState("");
  const [focus,setFocus]=useState("");
  const [requirements,setRequirements]=useState("");
  const [snapshot,setSnapshot]=useState("");
  const [requestId,setRequestId]=useState<string | null>(null);
  const context=CONTEXT[agent.agent_id];
  const resources=useQuery({queryKey:["agent-context",projectId,context?.page],enabled:Boolean(context),queryFn:async ({signal}) => {
    if(context?.page === "repository") {
      const response = await repository.analyses(projectId,signal);
      return (Array.isArray(response) ? response : response.items).filter(a => a.status === "completed" || a.status === "ready").map(a => ({id:a.id,label:`Analysis ${a.id.slice(0,8)} · ${a.status}`}));
    }
    if(context?.page === "quality") return (await quality.runs(projectId,{},signal)).items.map(r => ({id:r.id,label:`${r.profile} · ${r.status} · ${r.id.slice(0,8)}`}));
    if(context?.page === "recovery") return (await recovery.cases(projectId,signal)).items.map(c => ({id:c.id,label:`${c.state} · ${c.id.slice(0,8)}`}));
    if(context?.page === "delivery") return (await delivery.cases(projectId,{},signal)).items.map(c => ({id:c.id,label:`${c.state} · ${c.id.slice(0,8)}`}));
    return [];
  }});
  const launch=useMutation({mutationFn:async () => {
    const id=requestId ?? crypto.randomUUID(); setRequestId(id);
    const input:Json={};
    if(context) input[context.field]=resource;
    if(focus.trim()) input.focus=focus.trim();
    if(agent.agent_id === "requirements_analyst" && requirements.trim()) input.requirements_text=requirements.trim();
    return agents.start(projectId,{agent_id:agent.agent_id,version:agent.version,input,...(snapshot ? {snapshot_version:Number(snapshot)} : {})},id);
  },onSuccess:e => router.push(`/projects/${projectId}/agents/${e.execution_id}`)});
  const changed=() => {setRequestId(null);launch.reset();};
  return <form className="space-y-4" onSubmit={e => {e.preventDefault();if(!launch.isPending) launch.mutate();}}>
    <p className="text-sm text-muted">{agent.description}</p>
    <div className="flex flex-wrap gap-2"><Badge>{agent.max_steps} steps maximum</Badge><Badge>{agent.max_total_tokens.toLocaleString()} token limit</Badge><Badge>{agent.timeout_seconds}s deadline</Badge></div>
    {context && <QueryState query={resources}>{items => items.length ? <Field label={context.label} required>{props => <Select {...props} required value={resource} onChange={e => {setResource(e.target.value);changed();}}><option value="">Select recorded evidence…</option>{items.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}</Select>}</Field> : <Notice tone="info">No recorded evidence is available. <Link className="text-accent underline" href={`/projects/${projectId}/${context.page}`}>Open {context.label.toLowerCase()}</Link> to create it first.</Notice>}</QueryState>}
    {agent.agent_id === "requirements_analyst" && <Field label="Requirements to review" hint="Supply the text to analyse, or select an approved brief version below.">{props => <Textarea {...props} value={requirements} maxLength={20000} rows={5} onChange={e => {setRequirements(e.target.value);changed();}} />}</Field>}
    {agent.snapshot !== "none" && <Field label="Approved brief version" required={agent.snapshot === "required"} hint={<Link className="text-accent underline" href={`/projects/${projectId}/intelligence`}>Review approved versions in Intelligence</Link>}>{props => <Input {...props} type="number" min={1} step={1} required={agent.snapshot === "required"} value={snapshot} onChange={e => {setSnapshot(e.target.value);changed();}} />}</Field>}
    <Field label="Focus" hint="Optional. Tell the agent what to examine in this evidence.">{props => <Textarea {...props} rows={2} value={focus} maxLength={500} onChange={e => {setFocus(e.target.value);changed();}} />}</Field>
    <details className="text-sm"><summary className="cursor-pointer text-accent">Tools and permissions</summary><div className="mt-2 space-y-2 text-xs text-muted"><p>{agent.tools.join(", ") || "No tools declared."}</p><p>{agent.permissions.join(", ")}</p></div></details>
    <p className="text-xs text-muted">This starts metered AI work. The agent can propose changes. Operations requiring approval still wait for a person.</p>
    {launch.error && <Notice tone="warning" title="Agent could not start">{launch.error.message}</Notice>}
    <Button type="submit" variant="primary" disabled={launch.isPending || Boolean(context && !resource) || (agent.agent_id === "requirements_analyst" && !requirements.trim() && !snapshot)}>{launch.isPending ? "Starting agent…" : "Start agent"}</Button>
  </form>;
}
