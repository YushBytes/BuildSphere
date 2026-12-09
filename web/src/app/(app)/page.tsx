"use client";

import { ArrowUpRight, Box, GitFork, ListChecks, Sparkles } from "lucide-react";
import Link from "next/link";
import { Copilot } from "@/components/copilot";
import { ArchiveUpload } from "@/components/archive-upload";
import { ProjectOnboarding } from "@/components/project-onboarding";
import { useWorkspace } from "@/components/providers";
import { ButtonLink } from "@/components/ui/primitives";
import { ErrorState, LoadingBlock, QueryState } from "@/components/ui/states";
import { useProjects } from "@/lib/hooks";
import { usePreference } from "@/lib/storage";

const actions = [
  { path: "intelligence", title: "Plan an idea", icon: Sparkles },
  { path: "repository", title: "Import a repository", icon: GitFork },
  { path: "xray", title: "Explore architecture", icon: Box },
  { path: "quality", title: "Check quality", icon: ListChecks },
];

export default function HomePage() {
  const { current, loading, error, refetch } = useWorkspace();
  const projects = useProjects();
  const [lastProject, rememberProject] = usePreference("bs.project");
  if (loading) return <LoadingBlock label="Loading workspace" />;
  if (error) return <ErrorState error={error} onRetry={refetch} />;
  return <div className="mx-auto max-w-4xl space-y-7 py-5 lg:py-12">
    <header>
      <p className="mb-3 text-sm text-muted">{current?.organization.name ?? "BuildSphere workspace"}</p>
      <h1 className="max-w-3xl text-balance text-4xl font-semibold leading-[1.06] tracking-[-0.045em] lg:text-6xl">What would you like to build or understand today?</h1>
    </header>
    {!current ? <ButtonLink href="/settings" variant="primary">Create a workspace</ButtonLink> :
      <QueryState query={projects}>{rows => {
        const active = rows.filter(p => !p.is_archived);
        const project = active.find(p => p.id === lastProject) ?? active[0];
        if (!project) return <div className="space-y-4"><p>Create a project to describe your idea or import a repository.</p><ButtonLink href="/projects/new" variant="primary">Create your first project</ButtonLink></div>;
        return <>
          <label className="flex items-center gap-3 text-sm text-muted">Project
            <select className="max-w-[70%] rounded-lg border border-border bg-surface px-3 py-2 text-fg" value={project.id} onChange={e => rememberProject(e.target.value)}>
              {active.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <Copilot key={project.id} projectId={project.id} page="home" />
          <details className="rounded-xl border border-border bg-surface p-3">
            <summary className="cursor-pointer text-sm font-medium">Attach a repository archive</summary>
            <div className="mt-4"><ArchiveUpload key={`upload/${project.id}`} projectId={project.id}/></div>
          </details>
          <ProjectOnboarding key={`guide/${project.id}`} projectId={project.id}/>
          <nav aria-label="Project actions" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {actions.map(({path,title,icon: Icon}) => <Link key={path} className="flex min-h-20 flex-col justify-between gap-3 rounded-xl border border-border bg-surface p-3 text-sm hover:border-accent" href={`/projects/${project.id}/${path}`}><Icon className="size-4 text-accent" aria-hidden />{title}</Link>)}
          </nav>
          <section><h2 className="mb-2 text-lg font-semibold">Recent projects</h2>
            {[...active].sort((a,b) => b.updated_at.localeCompare(a.updated_at)).slice(0,5).map(p =>
              <Link className="flex items-center justify-between gap-4 border-t border-border py-3 text-sm hover:text-accent" href={`/projects/${p.id}`} key={p.id}>{p.name}<ArrowUpRight className="size-4" aria-hidden /></Link>)}
          </section>
        </>;
      }}</QueryState>}
    <Link href="/overview" className="text-sm text-muted underline">Open operational dashboard</Link>
  </div>;
}
