"use client";

import { useEffect, useRef } from "react";
import { useParams, usePathname, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { useSession } from "@/components/providers";
import { workspaceApi } from "@/lib/api/workspace";

const tools=new Set(["understand","repository","intelligence","code","xray","learn","workflows","quality","recovery","agents","sandbox","delivery","secrets","releases","deployments","artifacts","bench"]);
export function VisitTracker() {
  const {projectId}=useParams<{projectId?:string}>();
  const pathname=usePathname();
  const search=useSearchParams();
  const {session}=useSession();
  const client=useQueryClient();
  const observed=useRef(0);
  const version=search.get("version");
  useEffect(()=>{
    if(!projectId||!session?.userId||projectId==="new")return;
    const part=pathname.split("/")[3]??"overview";
    // Understand Source records its validated, resolved version itself.
    if(part==="understand")return;
    if(part!=="overview"&&!tools.has(part))return;
    observed.current=Math.max(Date.now(),observed.current+1);
    // This is a durable write, not a disposable read. Keep it alive across
    // navigation; the backend rejects older observations atomically.
    void workspaceApi.visit(projectId,part,version,new Date(observed.current).toISOString())
      .then(()=>client.invalidateQueries({queryKey:["workspace-portfolio"]}))
      .catch(()=>{/* Navigation remains available; never invent a successful visit. */});
  },[projectId,pathname,version,session?.userId,client]);
  return null;
}
