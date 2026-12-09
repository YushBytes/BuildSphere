"use client";

import {useEffect,useId,useRef,useState} from "react";
import {useSession} from "@/components/providers";
import {Button,ButtonLink} from "@/components/ui/primitives";
import {usePreference} from "@/lib/storage";

const steps=[
  {title:"Start with your goal",text:"Build an idea, understand existing code or improve a project. Your guide suggests the next useful step, and every stage stays available.",path:"",label:"Open project overview"},
  {title:"Import code for evidence",text:"Attach a repository archive or use a supported repository connection. Wait for its analysis before opening source and architecture views.",path:"repository",label:"Open repository imports"},
  {title:"Explore the architecture",text:"Inspect components in 3D, follow relationships and select a file. Search the entire analysis or narrow a directory when the repository is large. The graph and node table provide alternatives to 3D.",path:"xray",label:"Open Project X-Ray"},
  {title:"Read and learn",text:"Open immutable source, follow symbols or work through your project roadmap. Quiz and presentation content comes from the selected repository analysis.",path:"learn",label:"Open project learning"},
  {title:"Ask with project context",text:"Use Copilot on a source component or project page. Inspect its citations and background task. Live answers need a configured provider and usage allowance; sharing decision notes is optional.",path:"code",label:"Open code workspace"},
  {title:"Run a supported workflow",text:"Choose the checks for a read-only evidence review. Inspect the task map, results and any failure before continuing. Sensitive actions keep their own approval steps.",path:"workflows",label:"Open workflows"},
  {title:"Review before delivery",text:"Check quality evidence, review proposed repairs and inspect delivery readiness. A completed analysis or an AI suggestion does not approve a release.",path:"quality",label:"Open quality checks"},
] as const;

export function ProductTour({projectId}:{projectId:string}) {
  const {session}=useSession();
  const [completed,setCompleted]=usePreference(`bs.tour.${session?.userId}.${projectId}`);
  const [open,setOpen]=useState(false),[index,setIndex]=useState(0);
  const dialog=useRef<HTMLDialogElement>(null),titleId=useId(),textId=useId();
  useEffect(() => {const element=dialog.current;if(open && !element?.open) element?.showModal();else if(!open && element?.open) element.close();},[open]);
  const step=steps[index]!;
  return <>
    <Button size="sm" onClick={() => {setIndex(0);setOpen(true);}}>{completed === "done" ? "Revisit product tour" : "Take a product tour"}</Button>
    <dialog ref={dialog} aria-labelledby={titleId} aria-describedby={textId} onCancel={() => setOpen(false)} className="m-auto w-[min(600px,calc(100vw-2rem))] rounded-xl border border-border-strong bg-surface p-0 text-fg shadow-2xl">
      {open && <div className="max-h-[85dvh] space-y-4 overflow-auto overscroll-contain p-5">
        <div className="flex items-center justify-between gap-3"><p className="text-xs text-muted">BuildSphere tour · {index+1} of {steps.length}</p><Button size="sm" onClick={() => setOpen(false)}>Close tour</Button></div>
        <h2 id={titleId} className="text-xl font-semibold">{step.title}</h2>
        <p id={textId} className="text-sm leading-6 text-muted">{step.text}</p>
        <ButtonLink href={`/projects/${projectId}${step.path ? `/${step.path}` : ""}`}>{step.label}</ButtonLink>
        <div className="flex justify-between gap-3 border-t border-border pt-4">
          <Button disabled={index===0} onClick={() => setIndex(index-1)}>Previous tour step</Button>
          {index<steps.length-1 ? <Button variant="primary" onClick={() => setIndex(index+1)}>Next tour step</Button> : <Button variant="primary" onClick={() => {setCompleted("done");setOpen(false);}}>Finish tour</Button>}
        </div>
      </div>}
    </dialog>
  </>;
}
