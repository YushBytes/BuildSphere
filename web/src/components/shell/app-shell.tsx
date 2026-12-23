"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight, ChevronsLeft, ChevronsRight, Command, Hexagon, Menu, Mic, Moon, Sun, TriangleAlert, X } from "lucide-react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { IDENTITY_INVALID_EVENT, useRole, useSession, useTheme, useWorkspace } from "@/components/providers";
import { Button } from "@/components/ui/primitives";
import { LoadingBlock } from "@/components/ui/states";
import { platform } from "@/lib/api/endpoints";
import { shortId } from "@/lib/format";
import { useProjects } from "@/lib/hooks";
import { usePreference } from "@/lib/storage";
import { cn } from "@/lib/utils";
import type { GuideSelection } from "@/lib/api/guide";

import { FocusedFrame } from "@/components/focused/frame";
import { CommandMenu } from "./command-menu";
import { GLOBAL_NAV, type NavItem, PROJECT_NAV, PROJECT_OBJECTIVES, SECTION_LABELS } from "./nav";
import { useProjectContext } from "./project-context";
import { VisitTracker } from "@/components/workspace/visit-tracker";
const Copilot=dynamic(() => import("@/components/copilot").then(module => module.Copilot),{ssr:false,loading:() => <LoadingBlock label="Loading Copilot"/>});

export function AppShell({ children }: { children: ReactNode }) {
  const { session, loading } = useSession();
  const router = useRouter();
  const [sidebar, setSidebar] = usePreference("bs.sidebar");
  const collapsed = sidebar === "collapsed";
  const pathname = usePathname();
  // The mobile menu belongs to the page it was opened on: navigating closes it.
  const [mobileOpenOn, setMobileOpenOn] = useState<string | null>(null);
  const mobileOpen = mobileOpenOn === pathname;
  useEffect(() => {
    if (!loading && session && (!session.userId || !session.apiConfigured) && pathname !== "/") router.replace("/onboarding");
  }, [loading, session, router, pathname]);
  // An identity the API no longer accepts (deleted user, other backend, expired cookie) is never retried silently.
  useEffect(() => {
    const onInvalid = () => router.replace("/onboarding?reason=identity");
    window.addEventListener(IDENTITY_INVALID_EVENT, onInvalid);
    return () => window.removeEventListener(IDENTITY_INVALID_EVENT, onInvalid);
  }, [router]);

  if (!loading && pathname === "/" && !session?.userId) return <>{children}</>;
  if (loading || !session?.userId) {
    return (
      <div className="min-h-screen w-full bg-bg">
        <div className="mx-auto max-w-md p-10"><LoadingBlock rows={3} label="Checking identity" /></div>
      </div>
    );
  }
  if (["/", "/projects", "/import"].includes(pathname) || /^\/projects\/[^/]+\/guide$/.test(pathname)) {
    return <FocusedFrame banner={<DevIdentityBanner/>}>{children}</FocusedFrame>;
  }
  const openWorkspace = pathname === "/operations" || pathname === "/operations/projects";
  return (
    <div className="bs-app flex min-h-screen flex-col bg-bg" data-open-workspace={openWorkspace || undefined}>
      <DevIdentityBanner />
      <VisitTracker />
      <div className="flex flex-1">
        <Sidebar
          collapsed={collapsed && !openWorkspace}
          overlay={openWorkspace}
          mobileOpen={mobileOpen}
          onCloseMobile={() => setMobileOpenOn(null)}
          onToggle={() => setSidebar(collapsed ? "expanded" : "collapsed")}
        />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar onOpenMenu={() => setMobileOpenOn(pathname)} navigationOpen={mobileOpen} openWorkspace={openWorkspace} />
          <main id="main" className="mx-auto w-full max-w-[1560px] flex-1 px-4 py-6 md:px-7 lg:px-9">
            {children}
          </main>
        </div>
      </div>
      <CommandMenu />
    </div>
  );
}

export function DevIdentityBanner() {
  const { session } = useSession();
  const banner = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = banner.current;
    if (!element) return;
    const scope = element.closest<HTMLElement>(".bs-app") ?? element.parentElement;
    if (!scope) return;
    const measure = () => scope.style.setProperty("--bs-dev-banner-height", `${element.getBoundingClientRect().height}px`);
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => { window.removeEventListener("resize", measure); scope.style.removeProperty("--bs-dev-banner-height"); };
    }
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => { observer.disconnect(); scope.style.removeProperty("--bs-dev-banner-height"); };
  }, [session?.development]);
  if (!session?.development) return null;
  return (
    <div
      ref={banner}
      data-dev-identity-banner
      style={{ background: session.productionOverride
        ? "linear-gradient(var(--danger-bg), var(--danger-bg)), var(--bg)"
        : "linear-gradient(var(--warning-bg), var(--warning-bg)), var(--bg)" }}
      role="status"
      className={cn(
        "sticky top-0 z-50 flex items-center justify-center gap-2 border-b px-3 py-1 text-center text-xs",
        session.productionOverride ? "border-danger/40 bg-danger-bg text-danger" : "border-warning/30 bg-warning-bg text-warning",
      )}
    >
      <TriangleAlert className="size-3.5 shrink-0" aria-hidden />
      <span>
        {session.productionOverride
          ? "Production build using the UNVERIFIED development identity (explicit override). This is not authentication."
          : "Development mode: the identity is an unverified development stub (X-User-Id). No authentication provider is configured."}
      </span>
    </div>
  );
}

/** Global items are active on their own pages only; project sub-pages highlight their project item instead. */
export function isGlobalActive(href: string, pathname: string): boolean {
  if (href === "/") return pathname === "/";
  if (href === "/projects") return pathname === "/projects" || pathname === "/projects/new" || /^\/projects\/[^/]+$/.test(pathname);
  return pathname === href || pathname.startsWith(`${href}/`);
}

function NavLink({ item, href, active, collapsed, disabled }: { item: NavItem; href: string | null; active: boolean; collapsed: boolean; disabled?: boolean }) {
  const Icon = item.icon;
  const content = (
    <>
      <Icon className="size-4 shrink-0" aria-hidden />
      <span className={cn("truncate", collapsed && "lg:sr-only")}>{item.label}</span>
    </>
  );
  const cls = cn(
    "bs-nav-item group flex h-10 min-h-[44px] lg:min-h-0 items-center gap-2.5 rounded-md px-2.5 text-[13px] transition-colors",
    active ? "bs-nav-active bg-accent-bg text-fg" : "text-muted hover:bg-surface-2 hover:text-fg",
    collapsed && "lg:justify-center lg:px-0",
  );
  if (disabled || !href) {
    return (
      <span aria-disabled="true" title={`${item.label}: select a project first`} className={cn(cls, "cursor-not-allowed opacity-40 hover:bg-transparent hover:text-muted")}>
        {content}
      </span>
    );
  }
  return (
    <Link href={href} prefetch={false} aria-current={active ? "page" : undefined} title={collapsed ? item.label : item.description} className={cls}>
      {content}
    </Link>
  );
}

function Sidebar({ collapsed, overlay, mobileOpen, onCloseMobile, onToggle }: { collapsed: boolean; overlay: boolean; mobileOpen: boolean; onCloseMobile: () => void; onToggle: () => void }) {
  const pathname = usePathname();
  const router = useRouter();
  const navigationRef=useRef<HTMLElement>(null);
  const {current,memberships,setCurrent}=useWorkspace();
  useEffect(()=>{
    if(!mobileOpen)return;
    const media=window.matchMedia("(min-width: 64rem)");
    if(media.matches && !overlay)return;
    const previous=document.activeElement as HTMLElement|null;
    const overflow=document.body.style.overflow;
    document.body.style.overflow="hidden";
    const focusable=()=>Array.from(navigationRef.current?.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),select,input,[tabindex="0"]')??[]).filter(node=>node.getClientRects().length>0);
    focusable()[0]?.focus();
    const onKey=(event:KeyboardEvent)=>{
      if(event.key==="Escape"){event.preventDefault();onCloseMobile();return;}
      if(event.key!=="Tab")return;
      const targets=focusable(),first=targets[0],last=targets.at(-1);
      if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
      else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
    };
    const onResize=()=>{if(media.matches && !overlay)onCloseMobile();};
    document.addEventListener("keydown",onKey);media.addEventListener("change",onResize);
    return()=>{document.body.style.overflow=overflow;document.removeEventListener("keydown",onKey);media.removeEventListener("change",onResize);previous?.focus();};
  },[mobileOpen,onCloseMobile,overlay]);
  const [mode, setMode] = usePreference("bs.experience");
  const professional = mode === "professional";
  const routeProject = pathname.startsWith("/projects/") && pathname !== "/projects/new";
  const activeSection = routeProject ? pathname.split("/")[3] ?? "" : "";
  const projectId = useProjectContext();
  const project = useQuery({ queryKey: ["project", projectId], queryFn: ({ signal }) => platform.project(projectId as string, signal), enabled: Boolean(projectId) });
  return (
    <>
      {mobileOpen && <div className={cn("fixed inset-0 z-30 bg-black/60", !overlay && "lg:hidden")} onClick={onCloseMobile} aria-hidden />}
      <aside
        ref={navigationRef}
        role={mobileOpen?"dialog":undefined}
        aria-modal={mobileOpen||undefined}
        id="primary-navigation"
        data-shell="sidebar"
        data-overlay={overlay || undefined}
        data-open={mobileOpen || undefined}
        style={{ top: "var(--bs-dev-banner-height, 0px)", height: "calc(100vh - var(--bs-dev-banner-height, 0px))" }}
        aria-label="Primary"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-[244px] flex-col border-r border-border bg-surface transition-[width,transform] motion-reduce:transition-none",
          !overlay && "lg:sticky lg:top-0 lg:h-screen lg:translate-x-0 lg:visible",
          mobileOpen ? "visible translate-x-0" : "invisible -translate-x-full",
          !overlay && collapsed && "lg:w-[68px]",
        )}
      >
        <div className={cn("flex h-[60px] items-center gap-2.5 border-b border-border px-4", collapsed && "lg:justify-center lg:px-0")}>
          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-accent/35 bg-accent-bg text-accent"><Hexagon className="size-[18px]" aria-hidden strokeWidth={2.2} /></span>
          <span className={cn("min-w-0", collapsed && "lg:sr-only")}>
            <span className="block text-[16px] font-semibold tracking-[-0.04em] text-fg">BuildSphere</span>
            <span className="block text-[11px] font-normal tracking-normal text-subtle">Engineering workspace</span>
          </span>
          <button type="button" className={cn("ml-auto inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded p-1 text-muted hover:text-fg", !overlay && "lg:hidden")} onClick={onCloseMobile} aria-label="Close navigation">
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-5" aria-label="Main navigation">
          {memberships.length>0&&<label className="block text-xs text-muted lg:hidden">Workspace<select aria-label="Mobile workspace" className="mt-2 min-h-[44px] w-full rounded border border-border bg-surface-2 p-2 text-fg" value={current?.organization.id??""} onChange={event=>{setCurrent(event.target.value);onCloseMobile();router.push("/");}}>{memberships.map(m=><option key={m.organization.id} value={m.organization.id}>{m.organization.name}</option>)}</select></label>}
          <ul aria-label="Workspace" className="space-y-0.5">
            {GLOBAL_NAV.filter(item => item.href === "/" || item.href === "/projects").map(item => (
              <li key={item.label}><NavLink item={item} href={item.href ?? null} collapsed={collapsed} active={isGlobalActive(item.href ?? "", pathname)} /></li>
            ))}
          </ul>
          {projectId && <section aria-label="Project tools" className="space-y-1 border-t border-border pt-4">
            <Link href={`/projects/${projectId}`} className={cn("mb-2 block truncate rounded-md px-2.5 py-2 text-sm font-semibold hover:bg-surface-2", collapsed && "lg:sr-only")}>
              {project.data?.name ?? `Project ${shortId(projectId)}`}
            </Link>
            {PROJECT_OBJECTIVES.map(({ label, icon: Icon, routes }, index) => (
              <details key={`${projectId}/${routeProject}/${activeSection}/${label}/${mode}`} open={professional || routes.includes(activeSection) || (routeProject && !activeSection && index === 0)} className="group">
                <summary title={label} className={cn("flex min-h-10 cursor-pointer list-none items-center gap-2 rounded-md px-2.5 text-sm font-medium text-fg hover:bg-surface-2 [&::-webkit-details-marker]:hidden", collapsed && "lg:justify-center lg:px-0")}>
                  <Icon size={16} className="shrink-0 text-accent" aria-hidden />
                  <span className={cn("flex-1", collapsed && "lg:sr-only")}>{label}</span>
                  <ChevronRight size={14} className={cn("shrink-0 text-muted group-open:rotate-90", collapsed && "lg:hidden")} aria-hidden />
                </summary>
                <ul className={cn("ml-4 space-y-0.5 border-l border-border pl-2", collapsed && "lg:ml-0 lg:border-0 lg:pl-0")}>
                  {routes.map(route => {
                    const item = PROJECT_NAV.find(entry => entry.projectPath === route);
                    if (!item) return null;
                    return <li key={route}><NavLink item={item} href={`/projects/${projectId}/${route}`} collapsed={collapsed} active={activeSection === route} /></li>;
                  })}
                </ul>
              </details>
            ))}
          </section>}
          <section aria-label="Workspace operations" className="border-t border-border pt-3">
            <p className={cn("mb-1 px-2.5 text-xs text-muted", collapsed && "lg:sr-only")}>Workspace operations</p>
            <ul className="space-y-0.5">
              {GLOBAL_NAV.filter(item => item.href !== "/" && item.href !== "/projects").map(item => (
                <li key={item.label}><NavLink item={item} href={item.href ?? null} collapsed={collapsed} active={isGlobalActive(item.href ?? "", pathname)} /></li>
              ))}
            </ul>
          </section>
          <label className="block text-xs text-muted">
            <span className={collapsed ? "sr-only" : "mb-1 block"}>Experience</span>
            <select className="w-full rounded-lg border border-border bg-surface-2 p-2 text-fg" value={professional ? "professional" : "guided"} onChange={e => setMode(e.target.value)}>
              <option value="guided">Guided</option><option value="professional">Professional</option>
            </select>
          </label>
        </nav>
        {!overlay && <button
          type="button"
          onClick={onToggle}
          className="hidden h-11 items-center justify-center gap-2 border-t border-border text-xs text-muted hover:bg-surface-2 hover:text-fg lg:flex"
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {collapsed ? <ChevronsRight className="size-4" aria-hidden /> : <><ChevronsLeft className="size-4" aria-hidden /> Collapse</>}
        </button>}
      </aside>
    </>
  );
}

function Breadcrumbs() {
  const pathname = usePathname();
  const params = useParams<{ projectId?: string }>();
  const project = useQuery({ queryKey: ["project", params.projectId], queryFn: ({ signal }) => platform.project(params.projectId as string, signal), enabled: Boolean(params.projectId) });
  const parts = pathname.split("/").filter(Boolean);
  const crumbs: { label: string; href: string }[] = [{ label: "Home", href: "/" }];
  let href = "";
  parts.forEach((part, i) => {
    href += `/${part}`;
    let label = SECTION_LABELS[part] ?? part.charAt(0).toUpperCase() + part.slice(1);
    if (part === params.projectId) label = project.data?.name ?? shortId(part);
    else if (i > 0 && /^[0-9a-f-]{20,}$/.test(part)) label = shortId(part);
    crumbs.push({ label, href });
  });
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 items-center gap-1 text-xs text-muted">
        {crumbs.map((c, i) => (
          <li key={c.href} className={`${i < crumbs.length - 2 ? "hidden sm:flex" : "flex"} min-w-0 items-center gap-1`}>
            {i > 0 && <ChevronRight className="size-3 shrink-0 text-subtle" aria-hidden />}
            {i === crumbs.length - 1 ? (
              <span aria-current="page" className="truncate text-fg">{c.label}</span>
            ) : (
              <Link href={c.href} className="inline-flex min-h-6 min-w-6 items-center truncate hover:text-fg">{c.label}</Link>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

function Topbar({ onOpenMenu, navigationOpen, openWorkspace }: { onOpenMenu: () => void; navigationOpen:boolean; openWorkspace:boolean }) {
  const { projectId } = useParams<{projectId?: string}>();
  const pathname = usePathname();
  const page = pathname.split("/")[3] || "overview";
  const params = useSearchParams();
  const analysisId = ["xray", "repository", "code"].includes(page) ? params.get("analysis") ?? undefined : undefined;
  const nodeId = analysisId ? params.get("node") ?? undefined : undefined;
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [sourceContext, setSourceContext] = useState<{location: string; selection: GuideSelection} | null>(null);
  const guideButton = useRef<HTMLButtonElement>(null);
  const [guideNotice, setGuideNotice] = useState("");
  const contextual = page === "understand" || page === "learn" || page === "xray";
  const { memberships, current, setCurrent } = useWorkspace();
  const { theme, setTheme } = useTheme();
  const projects = useProjects();
  const selectedProject = useProjectContext();
  const router = useRouter();
  const locationKey = `${pathname}?${params.toString()}`;
  useEffect(() => {
    const open = (event: Event) => {
      const detail = (event as CustomEvent<{projectId:string;selection:GuideSelection}>).detail;
      if (!detail || detail.projectId !== projectId) return;
      setSourceContext({location:locationKey,selection:detail.selection}); setVoiceOpen(true); setCopilotOpen(false);
    };
    window.addEventListener("buildsphere:open-guide",open);
    return () => window.removeEventListener("buildsphere:open-guide",open);
  },[projectId,locationKey]);
  const closeGuide = () => {setVoiceOpen(false); setCopilotOpen(false); guideButton.current?.focus();};
  useEffect(() => {
    if (!voiceOpen && !copilotOpen) return;
    const escape = (event: KeyboardEvent) => { if(event.key === "Escape") {setVoiceOpen(false);setCopilotOpen(false);guideButton.current?.focus();} };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [voiceOpen,copilotOpen]);
  const first = Number(params.get("line")), last = Number(params.get("end") ?? params.get("line"));
  const range = Number.isSafeInteger(first) && Number.isSafeInteger(last) && first > 0 && last >= first && last-first < 80 ? {start_line:first,end_line:last} : {};
  const requestedMode = params.get("mode")?.toLowerCase();
  const selection: GuideSelection = {page, analysis_id:params.get("analysis"), version_id:params.get("version"),
    node_id:params.get("node"),path:params.get("file"),...range,
    mode:requestedMode === "product" || requestedMode === "journey" ? requestedMode : "architecture",
    relationship_id:page === "code" ? null : params.get("relationship"),topic_id:page === "code" ? null : params.get("topic"),step_id:page === "code" ? null : params.get("step"),finding_id:params.get("finding")};
  return (
    <header style={{ top: openWorkspace ? undefined : "var(--bs-dev-banner-height, 0px)" }} className={cn("z-20 flex h-[60px] items-center gap-3 border-b border-border bg-bg/95 px-3 backdrop-blur-xl md:px-7 lg:px-9",openWorkspace ? "relative" : "sticky top-0")}>
      <button type="button" className="bs-navigation-trigger flex size-10 min-h-[44px] min-w-[44px] items-center justify-center rounded-lg text-muted hover:bg-surface-2 hover:text-fg lg:hidden" onClick={onOpenMenu} aria-label="Open navigation" aria-expanded={navigationOpen} aria-controls="primary-navigation">
        <Menu className="size-5" aria-hidden />
      </button>
      {openWorkspace && <Link href="/" aria-label="BuildSphere home" className="mr-2 inline-flex min-h-11 shrink-0 items-center gap-2 text-fg sm:mr-5"><Hexagon className="size-5 text-accent" aria-hidden /><span className="hidden text-sm font-semibold tracking-tight sm:inline">BuildSphere</span></Link>}
      <Breadcrumbs />
      <div className="ml-auto flex items-center gap-2">
        {projectId && <div className="flex shrink-0 items-center gap-1">
          <button ref={guideButton} type="button" aria-label="Open voice project guide" aria-expanded={voiceOpen} aria-controls="project-copilot-panel"
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg border border-border bg-surface text-fg hover:border-accent"
            onClick={() => {setVoiceOpen(!voiceOpen);setCopilotOpen(false);}}><Mic className="size-4" aria-hidden /></button>
          <Button size="sm" aria-expanded={contextual ? undefined : copilotOpen} title={contextual ? "Jump to the selected source question" : undefined} onClick={() => {
            if (!contextual) { setCopilotOpen(!copilotOpen); return; }
            const target = document.getElementById("source-question");
            if (target instanceof HTMLTextAreaElement) {
              target.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
              target.focus({ preventScroll: true }); setGuideNotice("");
            } else setGuideNotice("Select a verified source in this workspace to ask a contextual question.");
          }}>Copilot</Button>
          {contextual && guideNotice && <p role="status" className="absolute right-3 top-full z-30 max-w-sm rounded border border-border bg-surface p-3 text-sm">{guideNotice}</p>}
          {(voiceOpen || (copilotOpen && !contextual)) && <aside id="project-copilot-panel" aria-label="Project assistance" className="absolute right-2 top-full z-30 mt-1 max-h-[calc(100dvh-120px)] w-[min(94vw,480px)] overflow-auto rounded-xl border border-border bg-surface p-4 shadow-lg">
            <div className="mb-2 flex items-center justify-between"><span className="text-xs text-muted">BuildSphere Copilot</span><Button variant="ghost" onClick={closeGuide} aria-label="Close project assistance"><X size={16} aria-hidden /></Button></div>
            <Copilot key={`${projectId}/${voiceOpen ? "guide" : "conversation"}`} initialMode={voiceOpen ? "guide" : "conversation"} projectId={projectId} page={page} analysisId={analysisId} nodeId={nodeId} selection={sourceContext?.location === locationKey ? sourceContext.selection : selection} locationKey={locationKey} />
          </aside>}
        </div>}
        {memberships.length > 0 && (
          <label className="hidden items-center gap-1.5 text-xs text-muted md:flex">
            <span className="sr-only">Workspace</span>
            <select
              aria-label="Select workspace"
              className="h-9 max-w-[180px] rounded-lg border border-border bg-surface px-2.5 text-xs text-fg hover:border-border-strong"
              value={current?.organization.id ?? ""}
              onChange={(e) => {setCurrent(e.target.value);router.push("/");}}
            >
              {memberships.map((m) => (
                <option key={m.organization.id} value={m.organization.id}>{m.organization.name}</option>
              ))}
            </select>
          </label>
        )}
        {(projects.data?.filter((p) => !p.is_archived).length ?? 0) > 0 && <label className="hidden items-center gap-1.5 text-xs text-muted lg:flex">
          <span className="sr-only">Project</span>
          <select aria-label="Select project" value={selectedProject ?? ""} onChange={(e) => e.target.value && router.push(`/projects/${e.target.value}`)} className="h-9 max-w-[190px] rounded-lg border border-border bg-surface px-2.5 text-xs text-fg hover:border-border-strong">
            <option value="" disabled>Select project</option>
            {projects.data?.filter((p) => !p.is_archived).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>}
        <button type="button" onClick={() => window.dispatchEvent(new Event("bs-open-command"))} aria-label="Open page search (Ctrl K)" className="flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-lg border border-border bg-surface px-2.5 text-xs text-muted hover:border-border-strong hover:text-fg md:min-h-9 md:min-w-9">
          <Command className="size-3.5" aria-hidden /> <span className="hidden xl:inline">Search pages</span><kbd className="hidden xl:inline rounded border border-border-strong bg-surface-2 px-1 py-0.5 font-mono text-[10px]">Ctrl K</kbd>
        </button>
        <Button variant="ghost" size="md" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} className="size-9 px-0">
          {theme === "dark" ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
        </Button>
        <UserMenu />
      </div>
    </header>
  );
}

function UserMenu() {
  const [signOutError,setSignOutError]=useState("");
  const [open, setOpen] = useState(false);
  const { session, clearUser } = useSession();
  const { role } = useRole();
  const me = useQuery({ queryKey: ["me"], queryFn: ({ signal }) => platform.me(signal), enabled: Boolean(session?.userId) });
  const router = useRouter();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  const initials = (me.data?.name ?? "?").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
  return (
    <div className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex size-7 min-h-[44px] min-w-[44px] items-center justify-center rounded-full border border-border bg-surface-2 text-[11px] font-semibold text-fg md:min-h-0 md:min-w-0"
        aria-label="Account menu"
      >
        {initials}
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-50 mt-2 w-64 rounded-lg border border-border-strong bg-surface p-2 shadow-xl">
          <div className="px-2 py-1.5">
            <p className="truncate text-[13px] font-medium">{me.data?.name ?? "Unknown user"}</p>
            <p className="truncate text-xs text-muted">{me.data?.email}</p>
            <p className="mt-1 text-[11px] text-subtle">
              Role in workspace: <span className="text-fg">{role ?? "—"}</span>
            </p>
            {session?.development && <p className="mt-1 text-[11px] text-warning">Unverified development identity</p>}
          </div>
          {signOutError&&<p role="alert" className="p-2 text-sm text-danger">{signOutError}</p>}
          <div className="my-1 border-t border-border" />
          <Link role="menuitem" href="/settings" onClick={() => setOpen(false)} className="block rounded px-2 py-1.5 text-[13px] text-muted hover:bg-surface-2 hover:text-fg">
            Settings
          </Link>
          {session?.mode === "oidc" && (
            <button
              role="menuitem"
              type="button"
              className="block w-full rounded px-2 py-1.5 text-left text-[13px] text-muted hover:bg-surface-2 hover:text-fg"
              onClick={async () => {
                setOpen(false);
                const r = await fetch("/api/auth/logout", { method: "POST" });
                const out = (await r.json().catch(() => ({}))) as { endSessionUrl?: string | null };
                if (!r.ok) { setSignOutError("Sign-out could not be confirmed. Try again."); setOpen(true); return; }
                setSignOutError("");
                await clearUser();
                if (out.endSessionUrl) window.location.assign(out.endSessionUrl);
                else router.replace("/onboarding");
              }}
            >
              Sign out
            </button>
          )}
          {session?.development && (
            <button
              role="menuitem"
              type="button"
              className="block w-full rounded px-2 py-1.5 text-left text-[13px] text-muted hover:bg-surface-2 hover:text-fg"
              onClick={async () => {
                setOpen(false);
                await clearUser();
                router.replace("/onboarding");
              }}
            >
              Switch development identity
            </button>
          )}
        </div>
      )}
    </div>
  );
}
