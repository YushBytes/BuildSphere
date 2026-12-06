"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight, ChevronsLeft, ChevronsRight, Hexagon, Menu, Moon, Sun, TriangleAlert, X } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { IDENTITY_INVALID_EVENT, useRole, useSession, useTheme, useWorkspace } from "@/components/providers";
import { Button } from "@/components/ui/primitives";
import { LoadingBlock } from "@/components/ui/states";
import { platform } from "@/lib/api/endpoints";
import { shortId } from "@/lib/format";
import { usePreference } from "@/lib/storage";
import { cn } from "@/lib/utils";

import { GLOBAL_NAV, type NavItem, PROJECT_NAV, SECTION_LABELS } from "./nav";

const LAST_PROJECT = "bs.project";

function useProjectContext(): string | null {
  const params = useParams<{ projectId?: string }>();
  const [last, setLast] = usePreference(LAST_PROJECT);
  useEffect(() => {
    if (params.projectId && params.projectId !== last) setLast(params.projectId);
  }, [params.projectId, last, setLast]);
  return params.projectId ?? last;
}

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
    if (!loading && session && (!session.userId || !session.apiConfigured)) router.replace("/onboarding");
  }, [loading, session, router]);
  // An identity the API no longer accepts (deleted user, other backend, expired cookie) is never retried silently.
  useEffect(() => {
    const onInvalid = () => router.replace("/onboarding?reason=identity");
    window.addEventListener(IDENTITY_INVALID_EVENT, onInvalid);
    return () => window.removeEventListener(IDENTITY_INVALID_EVENT, onInvalid);
  }, [router]);

  if (loading || !session?.userId) {
    return (
      <div className="mx-auto max-w-md p-10">
        <LoadingBlock rows={3} label="Checking identity" />
      </div>
    );
  }
  return (
    <div className="flex min-h-screen flex-col">
      <DevIdentityBanner />
      <div className="flex flex-1">
        <Sidebar
          collapsed={collapsed}
          mobileOpen={mobileOpen}
          onCloseMobile={() => setMobileOpenOn(null)}
          onToggle={() => setSidebar(collapsed ? "expanded" : "collapsed")}
        />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar onOpenMenu={() => setMobileOpenOn(pathname)} />
          <main id="main" className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-5 md:px-6">
            {children}
          </main>
        </div>
      </div>
    </div>
  );
}

export function DevIdentityBanner() {
  const { session } = useSession();
  if (!session?.development) return null;
  return (
    <div
      role="status"
      className={cn(
        "flex items-center justify-center gap-2 border-b px-3 py-1 text-center text-xs",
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
      <span className={cn("truncate", collapsed && "md:sr-only")}>{item.label}</span>
    </>
  );
  const cls = cn(
    "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] transition-colors",
    active ? "bg-accent-bg text-fg" : "text-muted hover:bg-surface-2 hover:text-fg",
    collapsed && "md:justify-center md:px-0",
  );
  if (disabled || !href) {
    return (
      <span aria-disabled="true" title={`${item.label}: select a project first`} className={cn(cls, "cursor-not-allowed opacity-40 hover:bg-transparent hover:text-muted")}>
        {content}
      </span>
    );
  }
  return (
    <Link href={href} aria-current={active ? "page" : undefined} title={collapsed ? item.label : item.description} className={cls}>
      {content}
    </Link>
  );
}

function Sidebar({ collapsed, mobileOpen, onCloseMobile, onToggle }: { collapsed: boolean; mobileOpen: boolean; onCloseMobile: () => void; onToggle: () => void }) {
  const pathname = usePathname();
  const projectId = useProjectContext();
  const project = useQuery({ queryKey: ["project", projectId], queryFn: ({ signal }) => platform.project(projectId as string, signal), enabled: Boolean(projectId) });
  return (
    <>
      {mobileOpen && <div className="fixed inset-0 z-30 bg-black/60 md:hidden" onClick={onCloseMobile} aria-hidden />}
      <aside
        aria-label="Primary"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-border bg-surface transition-transform md:sticky md:top-0 md:h-screen md:translate-x-0",
          mobileOpen ? "translate-x-0" : "-translate-x-full",
          collapsed ? "md:w-14" : "md:w-60",
        )}
      >
        <div className={cn("flex h-12 items-center gap-2 border-b border-border px-3", collapsed && "md:justify-center md:px-0")}>
          <Hexagon className="size-5 shrink-0 text-accent" aria-hidden strokeWidth={2.2} />
          <span className={cn("text-sm font-semibold tracking-tight", collapsed && "md:sr-only")}>BuildSphere</span>
          <button type="button" className="ml-auto rounded p-1 text-muted hover:text-fg md:hidden" onClick={onCloseMobile} aria-label="Close navigation">
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <nav className="flex-1 space-y-4 overflow-y-auto p-2" aria-label="Main navigation">
          <ul className="space-y-0.5">
            {GLOBAL_NAV.map((item) => (
              <li key={item.label}>
                <NavLink item={item} href={item.href ?? null} collapsed={collapsed} active={isGlobalActive(item.href ?? "", pathname)} />
              </li>
            ))}
          </ul>
          <div>
            <p className={cn("mb-1 truncate px-2.5 text-[11px] font-medium uppercase tracking-wide text-subtle", collapsed && "md:sr-only")}>
              {projectId ? (project.data?.name ?? `Project ${shortId(projectId)}`) : "Project (none selected)"}
            </p>
            <ul className="space-y-0.5">
              {PROJECT_NAV.map((item) => {
                const href = projectId ? `/projects/${projectId}/${item.projectPath}` : null;
                return (
                  <li key={item.label}>
                    <NavLink item={item} href={href} collapsed={collapsed} disabled={!projectId} active={Boolean(href && pathname.startsWith(href))} />
                  </li>
                );
              })}
            </ul>
          </div>
        </nav>
        <button
          type="button"
          onClick={onToggle}
          className="hidden h-9 items-center justify-center gap-2 border-t border-border text-xs text-muted hover:text-fg md:flex"
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {collapsed ? <ChevronsRight className="size-4" aria-hidden /> : <><ChevronsLeft className="size-4" aria-hidden /> Collapse</>}
        </button>
      </aside>
    </>
  );
}

function Breadcrumbs() {
  const pathname = usePathname();
  const params = useParams<{ projectId?: string }>();
  const project = useQuery({ queryKey: ["project", params.projectId], queryFn: ({ signal }) => platform.project(params.projectId as string, signal), enabled: Boolean(params.projectId) });
  const parts = pathname.split("/").filter(Boolean);
  const crumbs: { label: string; href: string }[] = [{ label: "Dashboard", href: "/" }];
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
          <li key={c.href} className="flex min-w-0 items-center gap-1">
            {i > 0 && <ChevronRight className="size-3 shrink-0 text-subtle" aria-hidden />}
            {i === crumbs.length - 1 ? (
              <span aria-current="page" className="truncate text-fg">{c.label}</span>
            ) : (
              <Link href={c.href} className="truncate hover:text-fg">{c.label}</Link>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

function Topbar({ onOpenMenu }: { onOpenMenu: () => void }) {
  const { memberships, current, setCurrent } = useWorkspace();
  const { theme, setTheme } = useTheme();
  return (
    <header className="sticky top-0 z-20 flex h-12 items-center gap-3 border-b border-border bg-bg/90 px-3 backdrop-blur md:px-6">
      <button type="button" className="rounded p-1 text-muted hover:text-fg md:hidden" onClick={onOpenMenu} aria-label="Open navigation">
        <Menu className="size-5" aria-hidden />
      </button>
      <Breadcrumbs />
      <div className="ml-auto flex items-center gap-2">
        {memberships.length > 0 && (
          <label className="hidden items-center gap-1.5 text-xs text-muted sm:flex">
            <span>Workspace</span>
            <select
              className="h-7 max-w-[180px] rounded-md border border-border bg-surface-2 px-2 text-xs text-fg"
              value={current?.organization.id ?? ""}
              onChange={(e) => setCurrent(e.target.value)}
            >
              {memberships.map((m) => (
                <option key={m.organization.id} value={m.organization.id}>{m.organization.name}</option>
              ))}
            </select>
          </label>
        )}
        <Button variant="ghost" size="sm" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
          {theme === "dark" ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
        </Button>
        <UserMenu />
      </div>
    </header>
  );
}

function UserMenu() {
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
        className="flex size-7 items-center justify-center rounded-full border border-border bg-surface-2 text-[11px] font-semibold text-fg"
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
