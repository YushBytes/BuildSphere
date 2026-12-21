"use client";

import { ArrowRight, Search, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { useProjects } from "@/lib/hooks";

import { useProjectContext } from "./project-context";
import { GLOBAL_NAV, PROJECT_NAV } from "./nav";

const GLOBAL_ITEMS = [...GLOBAL_NAV.map((item) => ({ label: item.label, description: item.description, href: item.href ?? "/" })),
  { label: "Create a project", description: "Add a project to the selected workspace", href: "/projects/new" }];

export function CommandMenu() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const projectId = useProjectContext();
  const pathname = usePathname();
  const router = useRouter();
  const projects = useProjects();

  function navigate(href: string) {
    dialog.current?.close();
    router.push(href);
  }

  useEffect(() => {
    const openMenu = () => {
      if (!dialog.current || dialog.current.open) return;
      setQuery("");
      dialog.current.showModal();
      input.current?.focus();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault(); openMenu();
      }
    };
    window.addEventListener("bs-open-command", openMenu);
    window.addEventListener("keydown", onKeyDown);
    return () => { window.removeEventListener("bs-open-command", openMenu); window.removeEventListener("keydown", onKeyDown); };
  }, []);

  const items = useMemo(() => {
    const projectItems = projectId ? PROJECT_NAV.map((item) => ({ label: item.label, description: item.description, href: `/projects/${projectId}/${item.projectPath}` })) : [];
    const projectLinks = (projects.data ?? []).filter(item => !item.is_archived)
      .map(item => ({ label: item.name, description: "Open project", href: `/projects/${item.id}` }));
    const all = [...projectItems, ...GLOBAL_ITEMS, ...projectLinks];
    const needle = query.trim().toLowerCase();
    if (!needle) return [...GLOBAL_ITEMS.slice(0, 3), ...projectLinks.slice(0, 5), ...projectItems];
    const terms = needle.split(/\s+/);
    return all.filter(item => terms.every(term => `${item.label} ${item.description}`.toLowerCase().includes(term)))
      .sort((a, b) => Number(b.label.toLowerCase().startsWith(needle)) - Number(a.label.toLowerCase().startsWith(needle)))
      .slice(0, 40);
  }, [projectId, projects.data, query]);

  return (
    <dialog ref={dialog} aria-label="Search BuildSphere pages" onClick={event => {
      if (event.target === event.currentTarget) dialog.current?.close();
    }} className="fixed inset-x-0 top-[12dvh] mx-auto w-[calc(100%_-_2rem)] max-w-xl overflow-hidden rounded-xl border border-border-strong bg-surface text-fg shadow-[var(--shadow-popover)] backdrop:bg-black/60">
      <section>
        <div className="flex items-center gap-3 border-b border-border px-4">
          <Search className="size-4 shrink-0 text-muted" aria-hidden />
          <label className="sr-only" htmlFor="command-search">Search pages</label>
          <input id="command-search" ref={input} value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => {
            if (event.key === "Enter" && items[0]) { event.preventDefault(); navigate(items[0].href); }
          }} placeholder="Find a project, page or tool…" className="h-14 min-w-0 flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-subtle" />
          <button type="button" aria-label="Close search" className="grid size-11 place-items-center rounded-md text-muted hover:bg-surface-2" onClick={() => dialog.current?.close()}><X size={16} aria-hidden /></button>
        </div>
        <div className="max-h-[min(60vh,520px)] overflow-y-auto p-2">
          <p className="px-2.5 py-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-subtle">{projectId ? "Pages and project tools" : "Workspace pages"}</p>
          {items.length ? items.map((item) => {
            const active = pathname === item.href;
            return <button type="button" key={item.href} onClick={() => navigate(item.href)} className="flex min-h-11 w-full items-center gap-3 rounded-lg px-2.5 text-left hover:bg-surface-2 focus-visible:bg-surface-2">
              <span className="min-w-0 flex-1"><span className="block truncate text-[13px] font-medium text-fg">{item.label}</span><span className="block truncate text-xs text-muted">{item.description}</span></span>
              {active ? <span className="text-[10px] text-subtle">Current</span> : <ArrowRight className="size-3.5 text-subtle" aria-hidden />}
            </button>;
          }) : <p className="px-3 py-8 text-center text-sm text-muted">No matching project, page or tool.</p>}
        </div>
        <div className="flex items-center justify-between border-t border-border px-4 py-2 text-[11px] text-subtle"><span>BuildSphere navigation</span><span>Enter to open</span></div>
      </section>
    </dialog>
  );
}
