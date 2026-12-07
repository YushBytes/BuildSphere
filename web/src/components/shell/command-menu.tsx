"use client";

import { ArrowRight, Command, Search } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { useProjectContext } from "./project-context";
import { GLOBAL_NAV, PROJECT_NAV } from "./nav";

const GLOBAL_ITEMS = [...GLOBAL_NAV.map((item) => ({ label: item.label, description: item.description, href: item.href ?? "/" })),
  { label: "Create a project", description: "Add a project to the selected workspace", href: "/projects/new" }];

export function CommandMenu() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const projectId = useProjectContext();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    const openMenu = () => { setQuery(""); setOpen(true); };
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault(); openMenu();
      } else if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("bs-open-command", openMenu);
    window.addEventListener("keydown", onKeyDown);
    return () => { window.removeEventListener("bs-open-command", openMenu); window.removeEventListener("keydown", onKeyDown); };
  }, []);

  useEffect(() => { if (open) requestAnimationFrame(() => input.current?.focus()); }, [open]);

  const items = useMemo(() => {
    const projectItems = projectId ? PROJECT_NAV.map((item) => ({ label: item.label, description: item.description, href: `/projects/${projectId}/${item.projectPath}` })) : [];
    const all = [...GLOBAL_ITEMS, ...projectItems];
    const needle = query.trim().toLowerCase();
    return needle ? all.filter((item) => `${item.label} ${item.description}`.toLowerCase().includes(needle)) : all;
  }, [projectId, query]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[70] flex items-start justify-center bg-black/55 px-4 pt-[12vh] backdrop-blur-sm" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}>
      <section role="dialog" aria-modal="true" aria-label="Search BuildSphere pages" className="w-full max-w-xl overflow-hidden rounded-xl border border-border-strong bg-surface shadow-[var(--shadow-popover)]">
        <div className="flex items-center gap-3 border-b border-border px-4">
          <Search className="size-4 shrink-0 text-muted" aria-hidden />
          <label className="sr-only" htmlFor="command-search">Search pages</label>
          <input id="command-search" ref={input} value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => {
            if (event.key === "Enter" && items[0]) { event.preventDefault(); router.push(items[0].href); setOpen(false); }
          }} placeholder="Jump to a page or tool…" className="h-14 min-w-0 flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-subtle" />
          <kbd className="rounded border border-border bg-surface-2 px-1.5 py-1 font-mono text-[10px] text-muted">ESC</kbd>
        </div>
        <div className="max-h-[min(60vh,520px)] overflow-y-auto p-2">
          <p className="px-2.5 py-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-subtle">{projectId ? "Pages and project tools" : "Workspace pages"}</p>
          {items.length ? items.map((item) => {
            const active = pathname === item.href;
            return <button type="button" key={item.href} onClick={() => { router.push(item.href); setOpen(false); }} className="flex min-h-11 w-full items-center gap-3 rounded-lg px-2.5 text-left hover:bg-surface-2 focus-visible:bg-surface-2">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-md border border-border bg-surface-2 text-muted"><Command className="size-3.5" aria-hidden /></span>
              <span className="min-w-0 flex-1"><span className="block truncate text-[13px] font-medium text-fg">{item.label}</span><span className="block truncate text-xs text-muted">{item.description}</span></span>
              {active ? <span className="text-[10px] text-subtle">Current</span> : <ArrowRight className="size-3.5 text-subtle" aria-hidden />}
            </button>;
          }) : <p className="px-3 py-8 text-center text-sm text-muted">No matching page. Page search does not search project data.</p>}
        </div>
        <div className="flex items-center justify-between border-t border-border px-4 py-2 text-[11px] text-subtle"><span>BuildSphere navigation</span><span>Enter to open</span></div>
      </section>
    </div>
  );
}
