"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { intelligence, quality, repository, runs } from "@/lib/api/endpoints";
import { itemsOf } from "@/lib/api/client";
import { usePreference } from "@/lib/storage";
import { useSession } from "@/components/providers";
import { suggestedJourneyStage } from "@/lib/journey-guidance";

export function ProjectJourney({projectId}: {projectId:string}) {
  const {session}=useSession();
  const [objective]=usePreference(`bs.objective.${session?.userId}.${projectId}`);
  const analysis = useQuery({queryKey:["analyses",projectId],queryFn:({signal}) => repository.analyses(projectId,signal)});
  const brief = useQuery({queryKey:["intelligence",projectId],queryFn:({signal}) => intelligence.overview(projectId,signal)});
  const checks = useQuery({queryKey:["quality-runs",projectId,"latest"],queryFn:({signal}) => quality.runs(projectId,{limit:1},signal)});
  const executions = useQuery({queryKey:["runs",projectId,"recent"],queryFn:({signal}) => runs.list(projectId,{limit:5},signal)});
  const analysed = itemsOf(analysis.data).find(a => a.status === "ready");
  const requirements = brief.data?.artifacts.requirements;
  const architecture = brief.data?.artifacts.architecture;
  const specification = brief.data?.artifacts.specification;
  const gate = checks.data?.items[0];
  const currentRun = executions.data?.items.find(run => run.workflow_type !== "project_copilot");
  const steps = [
    {title:"Understand",path:"repository",description:"Import code and review what the analysis can establish.",evidence:analysis.isError ? "Analysis unavailable" : analysed ? "A completed repository analysis is available" : analysis.isPending ? "Loading analysis" : "Import a repository to begin"},
    {title:"Plan",path:"intelligence",description:"Describe the goal, clarify requirements and review the specification.",evidence:brief.isError ? "Brief unavailable" : requirements ? requirements.stale ? "Requirements need review after changes" : `Requirements version ${String(requirements.version)}` : "Describe your idea and requirements"},
    {title:"Design",path:"intelligence",description:"Inspect the architecture and the decisions behind it.",evidence:architecture ? architecture.stale ? "Architecture needs review after changes" : `Architecture version ${String(architecture.version)}` : "No generated architecture loaded"},
    {title:"Visualize",path:"xray",description:"Explore components, dependencies and source evidence.",evidence:analysed ? `Analysis ${analysed.id.slice(0,8)} is available` : "A completed repository analysis is required"},
    {title:"Build",path:"workflows",description:"Review tasks and approvals, then monitor execution.",evidence:currentRun ? `Latest workflow is ${currentRun.status}` : executions.isError ? "Workflows unavailable" : specification?.decision === "approved" ? "Specification approved for planning" : "Review the specification before planning"},
    {title:"Test",path:"quality",description:"Run supported checks and inspect their evidence and coverage.",evidence:gate ? `Latest quality run is ${gate.status}; gate ${gate.gate_outcome ?? "pending"}` : checks.isError ? "Quality checks unavailable" : "No quality run loaded"},
    {title:"Improve",path:"recovery",description:"Review findings and proposed repairs, then verify the result.",evidence:gate?.gate_outcome === "PASS" ? "Latest gate passed; review findings for remaining work" : gate ? "Review the latest quality evidence" : "Begin with a quality check"},
    {title:"Prepare for delivery",path:"delivery",description:"Review the change set, readiness and required approvals.",evidence:"Delivery validates the exact revision and its quality gate"},
  ] as const;
  const suggested=suggestedJourneyStage({objective,analysis:Boolean(analysed),idea:Boolean(brief.data?.idea_revision),requirements:Boolean(requirements && !requirements.stale),architecture:Boolean(architecture && !architecture.stale),quality:Boolean(gate),gate:gate?.gate_outcome});
  const next=steps.find(step => step.title === suggested)!;
  const href = (step: (typeof steps)[number]) => {
    const analysis = step.path === "xray" && analysed ? `?analysis=${encodeURIComponent(analysed.id)}` : "";
    return `/projects/${projectId}/${step.path}${analysis}`;
  };
  return <section aria-label="Your project journey" className="grid min-w-0 overflow-hidden rounded-2xl border border-border bg-surface lg:grid-cols-[minmax(15rem,1fr)_minmax(0,2fr)]">
    <div className="flex flex-col items-start gap-4 border-b border-border bg-surface-2 p-5 sm:p-8 lg:border-b-0 lg:border-r">
      <h2 className="text-sm font-medium text-muted">Suggested next step</h2>
      <p className="text-balance text-3xl font-medium tracking-tight">{next.title}</p>
      <p className="max-w-prose text-sm leading-relaxed text-muted">{next.description}</p>
      <p className="text-sm">{next.evidence}</p>
      <Link href={href(next)} className="inline-flex min-h-11 items-center gap-2 font-medium text-accent underline underline-offset-4">
        Open {next.title.toLowerCase()} <ArrowRight size={17} aria-hidden />
      </Link>
    </div>
    <div className="min-w-0 p-5 sm:p-8">
      <h2 className="mb-3 text-lg font-semibold tracking-tight">Project journey</h2>
      <ol className="divide-y divide-border">{steps.map(step => (
        <li key={step.title}>
          <Link href={href(step)} prefetch={false} title={step.description} className="grid min-h-11 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 rounded-md px-2 py-3 hover:bg-surface-2 sm:grid-cols-[minmax(7rem,1fr)_minmax(0,2fr)_auto]">
            <span className="font-medium">{step.title}</span>
            <span className="col-start-1 row-start-2 text-sm text-muted sm:col-start-2 sm:row-start-1">{step.evidence}</span>
            <ArrowRight size={16} className="col-start-2 row-start-1 text-accent sm:col-start-3" aria-hidden />
          </Link>
        </li>
      ))}</ol>
    </div>
  </section>;
}
