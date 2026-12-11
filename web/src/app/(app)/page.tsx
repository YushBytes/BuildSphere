"use client";

import { ArrowUpRight, Box, GitFork, ListChecks, Plus, Sparkles } from "lucide-react";
import Link from "next/link";
import { Copilot } from "@/components/copilot";
import { ArchiveUpload } from "@/components/archive-upload";
import { ProjectOnboarding } from "@/components/project-onboarding";
import { ProjectEvidence } from "@/components/project-evidence";
import { Landing } from "@/components/entry/landing";
import { useSession } from "@/components/providers";
import { useWorkspace } from "@/components/providers";
import { ButtonLink } from "@/components/ui/primitives";
import { ErrorState, LoadingBlock, QueryState } from "@/components/ui/states";
import { useProjects } from "@/lib/hooks";
import { usePreference } from "@/lib/storage";

const actions = [
  { path: "intelligence", title: "Plan an idea", description: "Turn requirements into an engineering brief.", icon: Sparkles },
  { path: "repository", title: "Import a repository", description: "Bring your source into the workspace.", icon: GitFork },
  { path: "xray", title: "Explore architecture", description: "Follow the structure and connections in 3D.", icon: Box },
  { path: "quality", title: "Check quality", description: "Review findings and decide what to improve.", icon: ListChecks },
];

export default function HomePage() {
  const {session}=useSession();
  const { current, loading, error, refetch } = useWorkspace();
  const projects = useProjects();
  const [lastProject, rememberProject] = usePreference("bs.project");
  if (!session?.userId) return <Landing/>;
  if (loading) return <LoadingBlock label="Loading workspace" />;
  if (error) return <ErrorState error={error} onRetry={refetch} />;
  return <div className="bs-home">
    <div className="bs-workspace-line"><span className="flex items-center gap-2"><span className="bs-workspace-dot"/>{current?.organization.name ?? "BuildSphere workspace"}</span><Link href="/projects/new" className="flex items-center gap-1.5 hover:text-fg"><Plus className="size-3.5" aria-hidden/>New project</Link></div>
    <header className="bs-home-heading" data-enter>
      <p className="bs-eyebrow">Your engineering workspace</p>
      <h1>What would you like to build or understand today?</h1>
      <p>Ask a question, explore your code, or take the next step in your project.</p>
    </header>
    {!current ? <ButtonLink href="/settings" variant="primary">Create a workspace</ButtonLink> :
      <QueryState query={projects}>{rows => {
        const active = rows.filter(p => !p.is_archived);
        const project = active.find(p => p.id === lastProject) ?? active[0];
        if (!project) return <div className="bs-empty-project"><Box className="size-8 text-accent" aria-hidden/><h2>Create a place for your work</h2><p>Start with an idea or bring an existing repository.</p><ButtonLink href="/projects/new" variant="primary">Create your first project</ButtonLink></div>;
        return <>
          <div className="bs-home-grid">
            <div className="min-w-0 space-y-5">
              <label className="bs-project-picker">Working in
                <select value={project.id} onChange={e => rememberProject(e.target.value)}>
                  {active.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <Copilot key={project.id} projectId={project.id} page="home" suggestions={["Explain this project's architecture", "Where should I start reading the code?", "What should I review next?"]}/>
              <details className="bs-archive">
                <summary>Attach a repository archive <Plus className="size-4" aria-hidden/></summary>
                <div className="mt-4"><ArchiveUpload key={`upload/${project.id}`} projectId={project.id}/></div>
              </details>
            </div>
            <ProjectEvidence key={`evidence/${project.id}`} projectId={project.id}/>
          </div>
          <nav aria-label="Project actions" className="bs-action-grid">
            {actions.map(({path,title,description,icon: Icon}) => <Link key={path} className="bs-action" href={`/projects/${project.id}/${path}`}><span className="bs-action-icon"><Icon className="size-[18px]" aria-hidden/></span><ArrowUpRight className="bs-action-arrow size-4" aria-hidden/><h2>{title}</h2><p>{description}</p></Link>)}
          </nav>
          <div className="bs-home-bottom">
            <div className="min-w-0"><ProjectOnboarding key={`guide/${project.id}`} projectId={project.id}/></div>
            <section className="bs-recent"><div className="flex items-center justify-between gap-3"><h2>Recent projects</h2><Link href="/projects" className="text-xs text-muted hover:text-fg">View all <span aria-hidden>↗</span></Link></div>
              {[...active].sort((a,b) => b.updated_at.localeCompare(a.updated_at)).slice(0,5).map(p =>
                <Link href={`/projects/${p.id}`} key={p.id}><span className="bs-project-monogram">{p.name.slice(0,1).toUpperCase()}</span><span className="min-w-0 flex-1 truncate">{p.name}</span><ArrowUpRight className="size-4 text-muted" aria-hidden/></Link>)}
            </section>
          </div>
        </>;
      }}</QueryState>}
    <footer className="bs-home-footer"><span>BuildSphere · Ideas, source and engineering evidence.</span><Link href="/overview">Open operational dashboard <span aria-hidden>↗</span></Link></footer>
  </div>;
}
