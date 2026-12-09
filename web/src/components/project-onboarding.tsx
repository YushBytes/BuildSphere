"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSession } from "@/components/providers";
import { Button, Panel } from "@/components/ui/primitives";
import { intelligence, repository } from "@/lib/api/endpoints";
import { itemsOf } from "@/lib/api/client";
import { usePreference } from "@/lib/storage";
import { ProductTour } from "@/components/product-tour";

export function ProjectOnboarding({ projectId }: {projectId: string}) {
  const {session} = useSession();
  const [dismissed, setDismissed] = usePreference(`bs.onboarding.${session?.userId}.${projectId}`);
  const [objective, setObjective] = usePreference(`bs.objective.${session?.userId}.${projectId}`);
  const enabled = Boolean(session?.userId) && dismissed !== "hidden";
  const idea = useQuery({queryKey:["intelligence",projectId], queryFn:({signal}) => intelligence.overview(projectId,signal), enabled});
  const analyses = useQuery({queryKey:["analyses",projectId], queryFn:({signal}) => repository.analyses(projectId,signal), enabled});
  const analysed = itemsOf(analyses.data).some(a => a.status === "ready");
  const hasIdea = Boolean(idea.data?.idea_revision);
  const completed = objective === "build" ? hasIdea : analysed;
  if (dismissed === "hidden") return <Button size="sm" onClick={() => setDismissed(null)}>Resume project guide</Button>;
  return <Panel title="Start with your goal" actions={<Button size="sm" onClick={() => setDismissed("hidden")}>Hide guide</Button>}>
    <div className="space-y-4">
      <ProductTour projectId={projectId}/>
      <fieldset className="flex flex-wrap gap-3">
        <legend className="mb-2 text-sm">What brings you to this project?</legend>
        {([["build","Build an idea"],["understand","Understand existing code"],["improve","Improve quality"]] as const).map(([value,label]) =>
          <label key={value} className="flex items-center gap-2 text-sm"><input type="radio" name="project-objective" checked={objective === value} onChange={() => setObjective(value)}/>{label}</label>)}
      </fieldset>
      <ol className="space-y-2 text-sm">
        <li>✓ Workspace and project selected</li>
        <li>{completed ? "✓" : "○"} {objective === "build" ? "Describe your idea" : "Import and analyse your repository"}
          <Link className="ml-2 text-accent underline" href={`/projects/${projectId}/${objective === "build" ? "intelligence" : "repository"}`}>{completed ? "Review" : "Continue"}</Link>
        </li>
        {completed && <li><Link className="text-accent underline" href={`/projects/${projectId}/${objective === "build" ? "intelligence" : objective === "improve" ? "quality" : "xray"}`}>
          {objective === "build" ? "Review requirements and plan the build" : objective === "improve" ? "Check quality and review findings" : "Explore your architecture"}
        </Link></li>}
      </ol>
      {(idea.isError || analyses.isError) && <p role="status" className="text-xs text-warning">Some project progress could not be loaded. Open the linked task to retry.</p>}
      <p className="text-xs text-muted">Your chosen goal and guide visibility are remembered on this browser.</p>
    </div>
  </Panel>;
}
