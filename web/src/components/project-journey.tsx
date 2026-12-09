"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Panel } from "@/components/ui/primitives";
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
  return <Panel title="Your project journey" description="Open any stage and revisit it as the project changes. Evidence reflects the latest loaded records.">
    <div className="mb-4 rounded-lg border border-accent/40 bg-accent-bg p-3">
      <p className="text-sm font-medium">Suggested next step</p>
      <Link className="text-sm text-accent underline" href={`/projects/${projectId}/${next.path}`}>{next.title} · {next.description}</Link>
    </div>
    <ol className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{steps.map(step => <li key={step.title}>
      <Link className="block h-full rounded-lg border border-border p-3 hover:border-accent" href={`/projects/${projectId}/${step.path}`}>
        <h3 className="text-sm font-semibold">{step.title}</h3><p className="mt-1 text-xs text-muted">{step.description}</p><p className="mt-3 text-xs">{step.evidence}</p>
      </Link>
    </li>)}</ol>
  </Panel>;
}
